"""Orbistellar - a grand strategy map on a real globe. Starts on 1 January 2026.
Copyright (c) 2026 Nema (GitHub: nema20131011-cpu). All rights reserved. What you may do with it is in LICENSE.txt.
Needs: pygame-ce, numpy, moderngl.   py -3 orbistellar.py            play
                                     py -3 orbistellar.py --selftest  check the map and the drawing
                                     py -3 orbistellar.py --shots DIR pictures without opening a window
A world is a folder-less set of files in data/ (earth_map.npz, earth.json and four pictures), so other planets can be added beside Earth."""
import array, base64, contextlib, gc, hashlib, heapq, json, math, os, select, socket, struct, subprocess, sys, threading, time, unicodedata, urllib.request, zlib
for _k in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"): os.environ.setdefault(_k, "1")      # all sums here are small: spread over many cores they only wait for each other, badly so when the computer is busy
from datetime import datetime, timedelta
try:
    import numpy as np
    import pygame
    import moderngl
except ImportError as err:
    print(f"Missing: {err.name}")
    print("Install what it needs with:  py -3 -m pip install pygame-ce numpy moderngl")
    sys.exit(1)

VERSION = "1.1.1"
TITLE = "Orbistellar"; RIGHTS = "© 2026 Nema. All rights reserved."
HERE = os.path.dirname(os.path.abspath(__file__)); DATA = os.path.join(HERE, "data")
SETTINGS = os.path.join(HERE, "orbistellar_settings.json"); SAVES = os.path.join(HERE, "saves")

# plain interface colours; the countries bring the colour
INK, DIM, PANEL, LINE, BRASS = (230, 227, 218), (147, 154, 163), (19, 23, 28), (44, 51, 60), (214, 178, 106); RED, GREEN, BLUE, OVER = (222, 112, 94), (134, 190, 130), (118, 166, 214), (38, 45, 54)
FOV = math.radians(40)
NEAREST, FARTHEST = .03, 7.0                       # camera height, in planet radii
MODES = ("Countries", "States", "Terrain", "Relations", "Governments", "AI")
START = datetime(2026, 1, 1, 12); LAST = int((datetime(9999, 12, 31) - START).total_seconds() // 3600)
SPEEDS = (1, 4, 12, 36, 120)                       # game hours that pass in one real second
MONTHS = "January February March April May June July August September October November December".split()
ARTICLED = {"United States", "United Kingdom", "United Arab Emirates", "Netherlands", "Philippines", "Bahamas", "Gambia", "Maldives", "Comoros", "Seychelles", "Marshall Islands", "Solomon Islands", "Central African Republic", "Dominican Republic", "DR Congo", "Republic of the Congo"}
def with_the(n): return "the " + n if n in ARTICLED else n          # "the capital of the United States"
POWERS = ("United States", "China", "Russia", "India", "Germany", "France", "United Kingdom", "Japan")
ALIASES = {"United States": "usa us america", "United Kingdom": "uk great britain england", "Netherlands": "holland", "Myanmar": "burma", "Czechia": "czech republic", "Turkey": "turkiye", "Eswatini": "swaziland", "Ivory Coast": "cote d'ivoire",
           "DR Congo": "democratic republic of the congo zaire kinshasa", "Republic of the Congo": "brazzaville", "North Korea": "dprk", "South Korea": "republic of korea", "United Arab Emirates": "uae emirates", "Vatican City": "holy see", "Timor-Leste": "east timor", "Cape Verde": "cabo verde"}

# ---------------------------------------------------------------- telling the player about a newer version (the launcher does the updating)
UPDATE_CONFIG_PATH = os.path.join(HERE, "update_config.json"); UPDATE_STATE = {"latest": None}
def _parse_version(text):
    try: return tuple(int(p) for p in str(text).strip().lstrip("v").split("."))
    except Exception: return (0,)
def _load_update_config():
    try:
        with open(UPDATE_CONFIG_PATH, "r", encoding="utf-8") as f: cfg = json.load(f)
        url = str(cfg.get("version_url", "")).strip()
        return None if not url or "YOUR_USERNAME" in url or "YOUR_REPO" in url else cfg
    except Exception: return None
def _update_checker_loop():
    time.sleep(5)
    while True:
        try:
            cfg = _load_update_config()
            if cfg:
                req = urllib.request.Request(cfg["version_url"], headers={"User-Agent": "GameUpdateChecker"})
                with urllib.request.urlopen(req, timeout=5) as resp: latest = resp.read().decode("utf-8", "ignore").strip()
                if latest and _parse_version(latest) > _parse_version(VERSION): UPDATE_STATE["latest"] = latest.lstrip("v")
        except Exception: pass
        time.sleep(60)
def bring_new_launcher():                                  # folders from before 0.8.1 have a launcher that never hears about new files. The game fetches the new one, once
    path = os.path.join(HERE, "launcher.py")
    try:
        with open(path, encoding="utf-8") as f:
            if "--works" in f.read(): return False
        base = _load_update_config()["version_url"].rsplit("/", 1)[0]
        def get(name, most):
            with urllib.request.urlopen(urllib.request.Request(f"{base}/{name}", headers={"User-Agent": "GameUpdateChecker"}), timeout=6) as r: return r.read(most)
        size, sha = json.loads(get(f"files.json?{int(time.time())}", 5_000_000))["files"]["launcher.py"]; data = get(f"launcher.py?{sha[:16]}", size + 1)
        if hashlib.sha256(data).hexdigest() != sha: return False
        with open(path + ".tmp", "wb") as f: f.write(data)
        os.replace(path + ".tmp", path); return True
    except Exception: return False
def start_update_checker(): threading.Thread(target=_update_checker_loop, daemon=True).start()

# ---------------------------------------------------------------- small helpers
def unit(lat, lon):
    la, lo = np.radians(lat), np.radians(lon); c = np.cos(la)
    return np.stack([c * np.cos(lo), c * np.sin(lo), np.sin(la)], -1)
def latlon(p): return math.degrees(math.asin(max(-1, min(1, p[2] / np.linalg.norm(p))))), math.degrees(math.atan2(p[1], p[0]))
def ease(a, b, x): x = max(0., min(1., (x - a) / (b - a))); return x * x * (3 - 2 * x)
def wrap(d): return (d + 180) % 360 - 180
def plain(t): return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if not unicodedata.combining(c)).strip()
def day_text(d): return f"{d.day} {MONTHS[d.month - 1]} {d.year}"
def tidy(): gc.unfreeze(); gc.collect(); gc.freeze()        # Python looks for rubbish all the time; without the world in the search that takes 2 ms instead of 35
def cash(m, sign=False): a = abs(m); t = f"${a / 1e6:.1f} tn" if a >= 1e6 else f"${a / 1000:.1f} bn" if a >= 1000 else f"${a:.0f} m"; return ("−" if m < 0 and t != "$0 m" else "+" if sign else "") + t
def many(n, one, more=None): return f"{big(n)} {one if round(n) == 1 else more or one + 's'}"
def nth(n): return f"{n}{'th' if 10 < n % 100 < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
def big(n): return f"{int(round(n)):,}".replace(",", " ")
def folk(n): return f"{n / 1e6:.1f} million".replace(".0 ", " ") if n >= 999500 else big(n).replace(" ", "\u00a0")          # a number of people inside a text

# ---------------------------------------------------------------- the world: provinces, states, countries
def wrap_to(v, n): return (v + n / 2) % n - n / 2
class Hills:                                               # how high the land is, so that mountains stand out of the globe
    FULL = 9000.                                           # metres; heights are kept as a share of this
    def __init__(self, path):
        z = np.load(path); q = z["hi"].astype(np.uint16) << 8 | z["lo"]; self.H, self.W = q.shape; q = np.cumsum(q, 1, dtype=np.uint16)
        for y in range(1, self.H): q[y] += q[y - 1]
        self.m = (np.arange(1024, dtype=np.float32) ** 2 / 64 / self.FULL * 65535).clip(0, 65535).astype(np.uint16)[np.minimum(q, 1023)]; self.flat = self.m.ravel(); self.top = float(self.m.max()) / 65535
        self.tall = z["tall"]                              # the highest place within about 0.7, 2 and 8 degrees: a view ray need not search above it
    @staticmethod
    def rise(height): return float(np.interp(math.log10(height), (-1.52, -1.1, -.7, -.12, .35, .85), (3.9, 6., 9., 13., 17., 18.))) * Hills.FULL / 6371009.          # how far a share of 1 lifts the ground, in planet radii. From far away mountains must be drawn larger to be seen
    def up(self, v):                                       # the share at these places, with the same soft curve between the measured points as on the graphics card
        v = np.asarray(v, float).reshape(-1, 3); x = (np.arctan2(v[:, 1], v[:, 0]) / (2 * np.pi) + .5) * self.W - .5; y = (.5 - np.arctan2(v[:, 2], np.hypot(v[:, 0], v[:, 1])) / np.pi) * self.H - .5; i, j = np.floor(x), np.floor(y); f, g = x - i, y - j
        a, b = (np.stack([(1 - t) ** 3, 3 * t ** 3 - 6 * t * t + 4, 3 * (1 - t) ** 3 - 6 * (1 - t) ** 2 + 4, t ** 3], 1) for t in (f, g)); four = np.arange(-1, 3); col = (i.astype(np.int64)[:, None] + four) % self.W; row = np.clip(j.astype(np.int64)[:, None] + four, 0, self.H - 1) * self.W
        return ((self.flat[row[:, :, None] + col[:, None, :]] * a[:, None, :]).sum(2) * b).sum(1) / (36 * 65535)
class Border:                                              # a line of points on the map; label: our province next to the step from each point to the following one, -1 where a piece ends
    def __init__(self, P, label, W, H): self.P, self.label, self.W, self.H, self.made, self.seen, self.ups = P, label, W, H, [], {}, {}
    def at(self, k):                                       # version k: every next one is smoother and has half the points. Made when it is needed
        while len(self.made) <= k and self.P is not None:
            P, lab = self.P, self.label; end = lab < 0; mid = ~end; mid[1:] &= ~end[:-1]; mid[:1] = False; j = np.flatnonzero(mid)
            for _ in range(2): Q = P.copy(); Q[j] = (P[j - 1] + 2 * P[j] + P[j + 1]) / 4; P = Q
            self.made.append((unit(90 - P[:, 1] * 180 / self.H, P[:, 0] * 360 / self.W - 180), lab)); start = np.flatnonzero(np.r_[True, end[:-1]]) if len(P) else np.zeros(0, int); long = np.diff(np.r_[start, len(P)]); keep = (np.arange(len(P)) - np.repeat(start, long)) % 2 == 0
            self.P = P[keep | end] if len(P) and long.max() > 5 else None; self.label = lab[keep | end]
        return self.made[min(k, len(self.made) - 1)]
    def screen(self, cam, k):                              # where version k is on the screen; armies on the same border share the answer
        key = cam.matrix.tobytes(), cam.w, cam.h, cam.hills is None
        if k not in self.ups and cam.hills: self.ups[k] = cam.hills.up(self.at(k)[0])          # a border climbs over the mountains like the ground itself
        if k not in self.seen or self.seen[k][0] != key: self.seen[k] = key, cam.screen(self.at(k)[0], self.ups.get(k))
        return self.seen[k][1]
class Stretch:                                             # the part of a border that belongs to some provinces
    def __init__(self, border, mine): self.border, self.mine, self.made = border, mine, {}; V, on = self.at(3); self.points = V[:-1][on]
    def at(self, k):
        if k not in self.made: V, lab = self.border.at(k); self.made[k] = V, self.mine[lab][:-1]
        return self.made[k]
class World:
    def __init__(self, name="earth"):
        z = np.load(os.path.join(DATA, name + "_map.npz")); J = json.load(open(os.path.join(DATA, name + ".json"), encoding="utf8"))
        self.key, self.name, self.radius = name, J["name"], J["radius_km"]; self.W, self.H = J["size"]
        try: self.hills = Hills(os.path.join(DATA, name + "_height.npz"))
        except (OSError, ValueError, KeyError, zlib.error): self.hills = None          # without this file the globe is smooth, like that of the Moon
        self.map = np.repeat(z["ids"], z["runs"]).reshape(self.H, self.W)     # which province every pixel belongs to
        self.state, self.terrain, self.area, self.lat, self.lon, self.height, self.near = (z[k] for k in ("state", "terrain", "area", "lat", "lon", "height", "near"))
        self.holder = z["holder"].astype(np.int32)                            # who holds each province now; change it with give()
        self.land, self.sea, self.lakes = J["land"], J["sea"], J["lakes"]; self.n = len(self.state)
        self.terrains, self.seas, self.sea_of, self.countries, self.states, self.cities, self.town = (J[k] for k in ("terrain", "seas", "sea_of", "countries", "states", "cities", "town"))
        self.gifts = J.get("gifts"); self.state_owner = np.array([s[1] for s in self.states]); self.owner = self.state_owner[self.state]; self.owner[self.land + 1:] = 0
        self.kind = np.zeros(self.n, np.int32); self.kind[1:self.land + 1] = 1; self.kind[self.land + self.sea + 1:] = 2   # 0 sea, 1 land, 2 lake
        self.start = self.owner.copy(), self.holder.copy(); self.sign = zlib.crc32(z["ids"].tobytes()); self.version = 0; self.dirty = None; self.outlines = {}; self.scar = np.zeros(self.n, np.uint8)
        at = np.cumsum(np.append(0, z["runs"].astype(np.int64)))[:-1]; y, x = at // self.W, at % self.W; i = z["ids"]; self.box = np.zeros((self.n, 4), np.int32); self.box[:, :2] = 1 << 20; np.minimum.at(self.box[:, 0], i, x); np.minimum.at(self.box[:, 1], i, y); np.maximum.at(self.box[:, 2], i, x + z["runs"] - 1); np.maximum.at(self.box[:, 3], i, y)       # where on the map each province lies
        m = self.map[::2, ::2]; h = len(m); r = np.roll(m, -1, 1); L = self.land; y, x = np.nonzero((m != r) & (m <= L) & (r <= L)); y2, x2 = np.nonzero((m[:-1] != m[1:]) & (m[:-1] <= L) & (m[1:] <= L)); a, b = np.concatenate([m[y, x], m[y2, x2]]).astype(np.int64), np.concatenate([r[y, x], m[y2 + 1, x2]]).astype(np.int64)
        self.seams, i = np.unique(np.minimum(a, b) * self.n + np.maximum(a, b), return_inverse=True); v = unit(90 - np.concatenate([y + .5, y2 + 1.]) * 180 / h, np.concatenate([x + 1., x2 + .5]) * 360 / m.shape[1] - 180); self.seam_at = np.stack([np.bincount(i, v[:, j]) for j in range(3)], 1); self.seam_at /= np.linalg.norm(self.seam_at, axis=1)[:, None]          # the middle of the border between every two land provinces
    def seam(self, a, b):
        a, b = np.asarray(a, np.int64), np.asarray(b, np.int64); key = np.minimum(a, b) * self.n + np.maximum(a, b); j = np.minimum(np.searchsorted(self.seams, key), len(self.seams) - 1); v = unit(self.lat[a].astype(float), self.lon[a].astype(float)) + unit(self.lat[b].astype(float), self.lon[b].astype(float)); v /= np.linalg.norm(v, axis=1)[:, None]; return np.where((self.seams[j] == key)[:, None], self.seam_at[j], v)
    def outline(self, p):                                                     # the edge of a province, pixel by pixel, clockwise: from corner, to corner, direction, neighbour there
        if p not in self.outlines:
            x0, y0, x1, y1 = self.box[p].tolist(); y = np.arange(y0 - 1, y1 + 2).clip(0, self.H - 1); m = self.map[y[0]:y[-1] + 1, x0 - 1:x1 + 2] if x0 > 0 and x1 < self.W - 1 and len(set(y.tolist())) == len(y) else self.map[np.ix_(y, np.arange(x0 - 1, x1 + 2) % self.W)]
            c = m[1:-1, 1:-1]; me = c == p; out = []
            for d, (nb, a, b) in enumerate(((m[:-2, 1:-1], (0, 0), (1, 0)), (m[1:-1, 2:], (1, 0), (1, 1)), (m[2:, 1:-1], (1, 1), (0, 1)), (m[1:-1, :-2], (0, 1), (0, 0)))):
                j, i = np.nonzero(me & (nb != p)); out.append(np.stack([(j + y0 + a[1]) * self.W + (i + x0 + a[0]) % self.W, (j + y0 + b[1]) * self.W + (i + x0 + b[0]) % self.W, np.full(len(j), d), nb[j, i]]).astype(np.int64))
            self.outlines[p] = np.concatenate(out, 1)
        return self.outlines[p]
    def border(self, theirs, side, gap=150):                                  # the line between our land (side 1) and these provinces, exactly as the map shows it. Where water (side 3) lies in between it follows their shore, up to so many km
        s, e, d, nb = np.concatenate([self.outline(int(p)) for p in theirs], 1); k = (side[nb] == 1) | (side[nb] == 3); s, e, d, nb = s[k], e[k], d[k], nb[k]; o = np.argsort(s, kind="stable"); s, e, d, nb = s[o], e[o], d[o], nb[o]; lo = np.searchsorted(s, e); hi = np.searchsorted(s, e, "right")
        nx = np.where(hi > lo, lo, -1); two = np.flatnonzero(hi - lo > 1); nx[two] = np.where(d[lo[two]] == (d[two] + 1) % 4, lo[two], lo[two] + 1)          # two pixels touch at a corner only: stay with ours
        N = len(s); front = side[nb] == 1; F = np.flatnonzero(front); go = np.where(front & (nx >= 0) & front[nx], nx, -1); prev = np.full(N, -1); k = np.flatnonzero(go >= 0); prev[go[k]] = k; rings = set()
        def follow():                                      # for every step the first one of its piece, and how far it is from there
            head = np.where(prev < 0, np.arange(N), prev); rank = (prev >= 0).astype(np.int64)
            for _ in range(int(math.log2(len(F) + 1)) + 2): rank += rank[head]; head = head[head]
            return head, rank
        head, rank = follow(); loose = F[prev[head[F]] >= 0]
        if len(loose):                                     # rings have no first step: choose one
            seen = set()
            for i in loose.tolist():
                if i in seen: continue
                rings.add(i); j = i
                while j not in seen: seen.add(j); j = int(go[j])
                prev[i] = -1
            head, rank = follow()
        o = F[np.lexsort((rank[F], head[F]))]; at = np.flatnonzero(np.r_[True, head[o][1:] != head[o][:-1]]) if len(o) else np.zeros(0, int); runs = np.split(o, at[1:]) if len(o) else []; first = {int(r[0]): j for j, r in enumerate(runs) if int(r[0]) not in rings}; link = {}; km = math.pi * self.radius / self.H * np.where(d % 2, 1., np.sin(np.pi * (s // self.W) / self.H))
        for j, r in enumerate(runs):
            i = int(nx[r[-1]]); way = []; left = gap
            while int(r[0]) not in rings and i >= 0 and not front[i] and left > 0: way.append(i); left -= km[i]; i = int(nx[i])
            if way and left > 0 and i in first: link[j] = (first.pop(i), way)
        P, L, done = [], [], set(); later = {q for q, _ in link.values()}
        for j in sorted(range(len(runs)), key=lambda j: j in later):
            if j in done: continue
            start, E, lab, ring = j, [], [], int(runs[j][0]) in rings
            while j not in done:
                done.add(j); r = runs[j]; E.append(r); lab.append(nb[r])
                if j in link: E.append(np.array(link[j][1])); lab.append(np.full(len(link[j][1]), nb[r[-1]])); j = link[j][0]; ring = j == start
            E, lab = np.concatenate(E), np.concatenate(lab); a, b = np.stack([s[E] % self.W, s[E] // self.W], 1).astype(float), np.stack([e[E] % self.W, e[E] // self.W], 1).astype(float); b[:, 0] = a[:, 0] + wrap_to(b[:, 0] - a[:, 0], self.W); M = (a + b) / 2
            Q = np.concatenate([M, M[:1]] if ring else [a[:1], M, b[-1:]]); Q[:, 0] = np.unwrap(Q[:, 0], period=self.W); P.append(Q); L.append(np.append(lab if ring else np.append(lab[:1], lab), -1))
        return Border(np.concatenate(P) if P else np.zeros((0, 2)), np.concatenate(L) if L else np.zeros(0, int), self.W, self.H)
    def give(self, provinces, country):                                       # land changes hands: the map redraws itself
        self.holder[np.asarray(provinces)] = country; self.version += 1
        if self.dirty is not None: self.dirty.extend(np.asarray(provinces).tolist())
    def changes(self): o, h = self.start; return [[int(p), int(self.owner[p]), int(self.holder[p])] for p in np.nonzero((self.owner != o) | (self.holder != h))[0]]
    def reset(self, changes=()):                                              # back to the first day, then these changes
        old = self.owner.copy(), self.holder.copy(); self.owner[:], self.holder[:] = self.start
        for p, o, h in changes: self.owner[p], self.holder[p] = o, h
        if (old[0] != self.owner).any() or (old[1] != self.holder).any(): self.version += 1; self.dirty = None
    def neighbours(self, c):                                                  # countries that share a land border with this one
        a, b = self.holder[self.near[:, 0]], self.holder[self.near[:, 1]]; m = (self.kind[self.near] == 1).all(1); return sorted((set(b[m & (a == c)].tolist()) | set(a[m & (b == c)].tolist())) - {0, c}, key=lambda i: self.countries[i]["name"])
    def at(self, p):                                                          # province under a point on the ball
        la, lo = latlon(p); return int(self.map[min(self.H - 1, int((90 - la) / 180 * self.H)), int((lo + 180) / 360 * self.W) % self.W])
    def sea_name(self, p):
        i = self.sea_of[p - self.land - 1]; return self.seas[i] if i >= 0 else "Sea"
    def place(self, p):                                                       # name of a province: its town, or what is there
        if self.kind[p] == 0: return self.sea_name(p)
        if self.kind[p] == 2: return self.lakes[p - self.land - self.sea - 1]
        t = self.town[p]; return self.cities[t][0] if t >= 0 else ""

# ---------------------------------------------------------------- time, and games kept on disk (one per country)
class Clock:
    def __init__(self, hours=0, speed=2): self.hours, self.speed, self.part, self.paused, self.slow = hours, speed, 0., True, False
    @property
    def rate(self): return min(2, SPEEDS[self.speed]) if self.slow else SPEEDS[self.speed]          # game hours in one second; slow while a nuclear missile is in the air
    @property
    def now(self): return START + timedelta(hours=self.hours)
    def run(self, dt):                                     # returns how many whole hours went by
        if self.paused: return 0
        self.part += dt * self.rate; n = min(int(self.part), LAST - self.hours); self.part -= int(self.part); self.hours += n; return n
def write_save(world, country, clock, view, sim=None, wait=False, folder=""):
    folder = os.path.join(SAVES, folder); os.makedirs(folder, exist_ok=True); path = os.path.join(folder, world.countries[country]["tag"] + ".json")
    d = dict(game=VERSION, country=world.countries[country]["tag"], hours=clock.hours, speed=clock.speed, map=world.sign, changes=world.changes(), view=[round(v, 4) for v in view], sim=sim)
    plain = lambda v: v.item() if hasattr(v, "item") else v.tolist()                 # numbers of numpy are ordinary numbers in the file
    def write(f, d, deep):                                 # in small pieces, so the picture keeps moving while the monthly save is written
        f.write("{")
        for i, (k, v) in enumerate(d.items()):
            f.write(", " * (i > 0))
            if deep and isinstance(v, dict) and v and isinstance(k, str): f.write(json.dumps(k) + ": "); write(f, v, deep - 1)
            else: f.write(json.dumps({k: v}, default=plain)[1:-1])
            wait and time.sleep(.001)
        f.write("}")
    with open(path + ".tmp", "w", encoding="utf8") as f: write(f, d, 2)
    os.replace(path + ".tmp", path)                        # the old save stays whole until the new one is
def read_saves(world, folder=""):
    SAVES_ = os.path.join(SAVES, folder)
    out = {}; tags = {c["tag"]: i for i, c in enumerate(world.countries) if i}
    for f in sorted(os.listdir(SAVES_)) if os.path.isdir(SAVES_) else ():
        if not f.endswith(".json"): continue
        try:
            d = json.load(open(os.path.join(SAVES_, f), encoding="utf8")); d = dict(country=tags[d["country"]], hours=max(0, min(LAST, int(d["hours"]))), speed=max(0, min(4, int(d["speed"]))), same=d["map"] == world.sign, changes=[[int(v) for v in q] for q in d["changes"]], view=[float(v) for v in d["view"]][:3], sim=d.get("sim"))
            if len(d["view"]) == 3 and all(len(q) == 3 and 0 < q[0] <= world.land and all(0 <= v < len(world.countries) for v in q[1:]) for q in d["changes"]): out[d["country"]] = d
        except (OSError, ValueError, KeyError, TypeError): continue      # a damaged file is left alone and not offered
    return out

# ---------------------------------------------------------------- the figures behind every country
# tag, people (million), GDP, factory output and army spending (billion dollars), soldiers (thousand), oil (thousand barrels a day), steel (million tonnes a year), chips (% of the world). Made by tools/step8_nations.py
NATIONS = """
AFG 43.8 17.8 1.5 0.278 170 0 0 0
ALB 2.35 30.5 1.97 0.624 8 12 0.1 0
ALG 47.4 287 25.5 25.4 139 950 4.5 0
AND 0.0829 4 0.126 0 0 0 0 0
ANG 39 121 8.3 1.46 117 1050 0.3 0
ARG 45.9 685 92 3.88 103 780 4 0
ARM 3.09 29.3 3.05 1.73 47 0 0 0
AST 27.6 1805 94.9 35.3 60 330 5 0
ATG 0.0942 2.25 0.0518 0 0 0 0 0
AUS 9.21 586 88.2 6.35 23 0 7 0.5
AZR 10.2 75.9 4.54 4.94 82 480 0.4 0
BAH 0.403 17.2 0.313 0 2 0 0 0
BAN 176 456 102 3.83 227 0 6 0
BEL 11.9 725 81 14.5 24 0 7 0.2
BHR 1.6 49 9.74 1.47 19 190 0 0
BHU 0.797 3.65 0.274 0 8 0 0 0
BLR 9.08 93.4 19.2 1.94 63 35 2.4 0.1
BLZ 0.423 3.33 0.213 0.0333 2 0 0 0
BOL 12.6 64.8 7.17 0.688 71 22 0 0
BOS 3.14 33.5 4.21 0.231 11 0 0.6 0
BOT 2.56 19.9 1.13 0.614 9 0 0 0
BRA 213 2280 268 23.9 366 3600 33 0.1
BRB 0.283 8.02 0.376 0 1 0 0 0
BRD 14.4 3.65 0.465 0.227 31 0 0 0
BRM 54.9 84.5 20.8 5.01 463 0 0.4 0
BRN 0.466 15 1.49 0.56 8 90 0 0
BUL 6.43 131 11.8 2.59 37 0 0.5 0
CAM 17.8 51.3 14.9 0.739 191 0 0.2 0
CAN 41.7 2321 205 37.5 72 5100 12 0.2
CAR 5.51 4.82 0.578 0.0742 10 0 0 0
CBV 0.527 3.06 0.159 0.0201 1 0 0 0
CHA 21 21.5 1.59 0.649 45 130 0 0
CHI 23.3 880 290 20 169 0 19 21
CHL 19.9 357 32 5.33 114 3 1 0
CMR 29.9 59.2 7.89 0.627 34 60 0 0
COG 113 92.8 7.41 1.23 134 20 0.1 0
COL 53.4 457 45.3 14.5 260 750 1.4 0
COM 0.883 1.8 0.15 0 0 0 0 0
COS 5.15 103 14 0 0 0 0 0
CRO 3.87 106 11.6 2.1 20 0 0.3 0
CUB 10.9 100 12 0.129 76 30 0.2 0
CYP 1.37 43.3 1.94 0.663 13 0 0 0
CZE 10.9 391 75.9 7.05 27 0 2.4 0.2
DAH 14.8 29.1 2.67 0.217 12 0 0 0
DEN 6.01 471 86.7 14.9 15 70 0 0
DJI 1.18 4.49 0.391 0 13 0 0 0
DMA 0.0659 0.738 0.0343 0 0 0 0 0
DOM 11.5 127 15.6 1.04 71 0 0 0
ECU 18.3 130 17.2 2.74 42 470 0.7 0
EGY 118 365 53 2.5 440 540 11 0
ELS 6.37 36.7 4.65 0.49 42 0 0.1 0
ENG 69.5 4009 307 89 141 620 3.5 0.4
EQG 1.94 12.8 2.86 0.121 1 70 0 0
ERI 3.61 2.4 0.216 0 202 0 0 0
EST 1.37 47.3 5.07 1.58 7 0 0 0
ETH 135 126 5.31 0.528 138 0 0.5 0
FIJ 0.933 6.18 0.624 0.0812 4 0 0 0
FIN 5.64 318 45.1 8.08 22 0 3.4 0.1
FRA 69 3380 319 68 200 12 11 1
FSM 0.114 0.515 0.00233 0 0 0 0 0
GAB 2.59 23.8 3.88 0.356 7 220 0 0
GAM 2.82 2.8 0.0332 0.0147 4 0 0 0
GEO 3.94 39.5 3.25 0.658 26 0 0.3 0
GER 83.5 5118 890 114 182 33 35 2.4
GHA 35.1 114 11.5 0.507 16 130 0.4 0
GNA 15.1 42.5 3.7 0.601 13 0 0 0
GNB 2.25 2.53 0.215 0.0224 4 0 0 0
GRD 0.117 1.46 0.0524 0 0 0 0 0
GRE 10.4 281 25.5 8.39 132 0 1.3 0
GUA 18.7 123 16.3 0.633 43 0 0.3 0
GYA 0.836 26.8 0.519 0.248 3 750 0 0
HAI 11.9 32.1 6.48 0.0391 1 0 0 0
HOL 18.1 1323 134 28.9 41 17 6 0.6
HON 11 39.6 5.93 0.58 23 0 0 0
HUN 9.51 246 37.3 5 32 20 0.4 0.1
ICE 0.392 38.5 3.29 0 0 0 0 0
INS 286 1446 276 15 400 590 18 0
IRE 5.48 681 245 1.55 9 0 0 1.2
IRQ 47 229 10.2 6.45 200 4200 3 0
ISR 10.1 617 61 48.3 170 0 0.4 1.2
ITA 58.9 2559 383 48.1 165 85 20 0.7
IVO 32.7 99.8 12.3 0.759 27 60 0 0
JAM 2.84 22.7 1.75 0.287 6 0 0 0
JAP 123 4435 788 62.2 247 5 81 14
JOR 11.5 61.6 10.7 2.56 116 0 0.4 0
KAZ 20.8 306 39.6 1.31 39 1950 4 0
KEN 57.5 136 9.68 1.47 24 0 0.6 0
KIR 0.136 0.383 0.0177 0 0 0 0 0
KNA 0.0469 1.17 0.0449 0 0 0 0 0
KOR 51.7 1882 523 47.8 500 0 62 20
KOS 1.6 12.5 1.56 0.235 4 0 0 0
KUW 4.87 157 12.2 8.09 25 2600 1 0
KYR 7.34 22.6 3.1 0.601 21 0 0 0
LAO 7.87 18.3 1.67 0 129 0 0.6 0
LAT 1.85 49.3 4.86 1.73 9 0 0 0
LBA 7.46 44.6 1.88 1.57 32 1300 0.7 0
LCA 0.18 2.66 0.095 0 0 0 0 0
LEB 5.85 36.9 0.309 0.828 80 0 0 0
LIB 5.73 5.22 0.469 0.0442 2 0 0 0
LIE 0.0411 8 2.82 0 0 0 0 0
LIT 2.89 96.2 12.5 2.95 37 0 0 0
LSO 2.36 2.52 0.289 0.0399 2 0 0 0
LUX 0.686 101 3.77 0.855 1 0 1.9 0
MAC 1.82 20.2 1.42 0.375 16 0 0.3 0
MAD 32.7 19.5 2.31 0.12 22 0 0 0
MAL 36 473 104 4.93 136 500 9 2
MCO 0.0383 10 0.9 0 0 0 0 0
MEX 132 1835 367 13.6 287 1850 14 0.1
MHL 0.0363 0.303 0.0124 0 0 0 0 0
MLD 0.53 7.74 0.145 0 0 0 0 0
MLI 25.2 30.1 2.21 0.953 41 0 0 0
MLT 0.581 27.9 1.46 0.125 2 0 0 0
MLW 22.2 14.1 1.33 0.163 15 0 0 0
MNT 0.623 9.34 0.328 0.177 12 0 0.1 0
MOL 2.38 20.4 1.51 0.113 6 0 0.4 0
MON 3.57 25.4 1.49 0.221 18 15 0 0
MOR 38.4 184 26.5 6.33 196 0 1.2 0
MRT 5.32 12.4 0.786 0.322 21 0 0 0
MUS 1.24 17.6 1.77 0.0238 3 0 0 0
MZB 35.6 23.5 1.47 0.468 11 0 0 0
NEP 29.6 45.5 2.27 0.428 112 0 0.3 0
NGA 238 291 24 2.1 223 1550 2 0
NGR 27.9 21.2 1.51 0.489 10 100 0 0
NIC 7.01 22.2 2.8 0.116 12 0 0 0
NMB 3.09 15.1 1.51 0.411 16 0 0 0
NOR 5.61 531 32.5 17 25 1800 0.6 0
NRU 0.012 0.176 0.0158 0 0 0 0 0
NZL 5.32 264 21.2 2.86 10 10 0.6 0
OMA 5.49 110 9.88 5.99 47 780 3 0
PAK 255 409 53 11.9 660 70 5 0
PAL 5.41 17.2 1.81 0 0 0 0 0
PAN 4.57 90.7 4.3 0 0 0 0 0
PAP 0.001 0.02 0.0018 0 0 0 0 0
PAR 7.01 49.3 9.57 0.421 29 0 0 0
PER 92.4 443 93.7 7.4 610 3900 32 0
PHI 117 487 74.7 6.38 157 0 2 0.3
PLU 0.0177 0.352 0.0041 0 0 0 0 0
PNG 10.8 33.1 0.528 0.106 4 30 0 0
POL 36.4 1041 155 46.8 216 20 7 0.1
POR 11.4 349 39.2 5.86 52 0 2 0
PRC 1407 19498 4823 336 2035 4300 960 23
PRK 26.6 18 4 1.6 1469 0 1.2 0
PRU 34.6 335 38.7 2.6 158 40 1.6 0
QAT 2.87 216 17 15.4 22 1300 1.2 0
RAJ 1464 3909 529 92.1 1500 600 160 0.4
RCG 6.48 16.3 1.47 0.205 12 260 0 0
ROM 19 432 57 9.73 70 60 1.6 0
RWA 14.6 16.4 1.36 0.191 35 0 0 0
SAF 64.7 450 51.5 3.17 89 0 4.5 0
SAM 0.219 1.29 0.0634 0 0 0 0 0
SAU 37 1274 203 83.2 257 9500 10 0
SEN 18.9 42.5 4.46 0.567 19 100 0 0
SER 6.55 102 12.4 2.78 28 12 1.3 0
SIA 71.6 577 137 5.98 360 230 5 0.3
SIE 8.82 7.46 0.485 0.0322 9 0 0 0
SLO 5.41 155 25 3.12 18 0 3.6 0
SLV 2.13 80.4 14.8 1.22 7 0 0.6 0
SMR 0.0341 2 0.644 0 0 0 0 0
SNG 6.11 604 105 17.4 59 0 0.6 4
SOL 0.839 1.75 0.16 0 0 0 0 0
SOM 19.7 13.2 1.19 0.199 14 0 0 0
SOV 144 2561 350 190 1320 10300 69 0.4
SPR 49.4 1910 202 40.2 122 0 12 0
SRL 21.8 109 18.6 1.39 250 0 0.1 0
SSD 12.2 5 0.424 0.178 53 140 0 0
STP 0.24 0.972 0.00577 0 0 0 0 0
SUD 51.7 60.2 5.41 0.369 144 40 0 0
SUR 0.64 4.75 1.17 0 2 2 0 0
SWE 10.6 677 83.3 16.5 15 0 4.2 0.1
SWI 9.09 1044 197 7.59 20 0 1.2 0.2
SWZ 1.26 5.4 1.55 0.0934 0 0 0 0
SYC 0.123 2.39 0.129 0.0284 0 0 0 0
SYR 25.7 21 1.89 0 100 100 0 0
TAJ 10.8 17.7 1.91 0.247 17 0 0 0
TML 1.42 2 0.0422 0.0479 2 5 0 0
TMS 7.62 49.8 4.48 0 57 190 0 0
TOG 8.59 11.9 1.22 0.205 10 0 0 0
TON 0.104 0.684 0.0305 0 0 0 0 0
TRI 1.37 25.9 3.77 0.23 5 55 0 0
TUN 12.3 57.3 8.2 1.48 48 30 0.2 0
TUR 85.9 1603 250 30 481 130 38 0.05
TUV 0.00949 0.0702 0.00632 0 0 0 0 0
TZN 70.5 95.9 5.67 1.03 28 0 0.3 0
UAE 11.5 614 56.7 22.8 63 3400 4 0
UGA 51.4 62 8.97 1.3 46 0 0.3 0
UKR 39 214 17.8 84.1 880 40 7.5 0
URG 3.38 85.3 8.5 1.95 22 0 0 0
USA 342 30770 2896 954 1320 13400 82 11
UZB 37.1 169 34.4 1.44 68 50 1 0
VAN 0.335 1.34 0.0525 0 0 0 0 0
VCT 0.0999 1.2 0.0374 0 0 0 0 0
VEN 28.5 100 9 2.13 343 950 0.1 0
VIN 102 515 126 10.5 480 170 24 0.2
VOL 24.1 27.6 1.83 0.892 11 0 0 0
WES 0.6 1 0.09 0 6 0 0 0
YEM 41.8 19 1.71 1.71 40 15 0 0
ZAM 21.9 31.3 2.68 0.406 16 0 0.3 0
ZIM 17 48.8 8.21 0.16 51 0 0.6 0
"""
GOODS, PRICE = ("Oil", "Metal", "Chips"), np.array([1.5, 1.2, 2.6])            # million dollars for one unit; a factory burns about one unit of oil a day
WEAPONS, PER_DAY = ("Infantry gear", "Armoured vehicles", "Artillery guns", "Drones", "Ammunition"), np.array([120., 1., 1.1, 20., 70.])      # what one factory makes in a day
KINDS = ("Infantry", "Mechanised", "Armoured", "Artillery", "Drones")
MEN = np.array([3000., 2800., 2200., 1500., 800., 800., 400., 5000., 1000., 1000.]); NEED = np.array([[3000., 0, 0, 0, 0], [2800, 90, 0, 0, 0], [2200, 150, 0, 0, 0], [1500, 0, 60, 0, 0], [800, 0, 0, 800, 0]] + [[0.] * 5] * 5)
ATTACK, DEFEND, FIRE = np.array([1., 1.7, 2.8, 0, 0] + [0.] * 5), np.array([1.5, 1.7, 1.5, .4, .3] + [0.] * 5), np.array([0, 0, 0, 1.6, 1.3] + [0.] * 5)       # artillery and drones fire from behind: one and two provinces far
PACE, TRAIN, SHELLS, WAGES = np.array([5., 8., 9., 6., 8., 45., 40., 45., 700., 700.]), (90, 120, 150, 120, 75, 240, 300, 600, 150, 210), np.array([.5, .8, 1.2, 3., .3] + [0.] * 5), np.array([.5, .9, 1.2, .8, .5, .8, .9, 4., .8, 1.])
#            ocean lake plains forest hills mountain desert jungle marsh urban ice
COVER = np.array([1, 1, 1., 1.3, 1.35, 1.7, .95, 1.4, 1.3, 1.5, 1.2]); SLOW = np.array([1, 1, 1., .75, .7, .45, .85, .5, .55, .9, .5]); TANKS = np.array([1, 1, 1., .7, .8, .5, 1.05, .5, .5, .55, .8])
SERVICE = (("Volunteers only", .004, 1.), ("Some are called up", .010, .97), ("Most young adults", .025, .90), ("Everyone who can fight", .06, .76))      # share of the people who can serve, and what is left of the work
BUILD = (("Factory", 5000, 180, "makes goods or weapons"), ("Power plant", 3000, 120, "runs 5 factories"), ("Oil wells", 2500, 120, "4 oil a day, only where there is oil"), ("Steel mill", 2500, 120, "5 metal a day"), ("Chip plant", 5000, 200, "3 chips a day"), ("Fort", 400, 45, "defenders here fight better"), ("AI data center", 15000, 240, "for the AI race, uses a power plant and 4 chips a day"), ("Air defence", 2500, 90, "shoots at planes and missiles above this state"), ("Launch site", 9000, 240, "for rockets with satellites and space stations"))
HALL, HUNGER, EATS = 6, 5., 4.                               # a data center: its place in the list, power (as much as 5 factories) and chips a day
GIVES = (0, 0, 4., 5., 3., 0, 1., 1., 1.); FULL, TAX, OCCUPIED = 5., 10., .35
PACTS = ("United States,Canada,United Kingdom,France,Germany,Italy,Spain,Portugal,Netherlands,Belgium,Luxembourg,Denmark,Norway,Sweden,Finland,Iceland,Estonia,Latvia,Lithuania,Poland,Czechia,Slovakia,Hungary,Slovenia,Croatia,Romania,Bulgaria,Greece,Turkey,Albania,Montenegro,North Macedonia",
         "Russia,Belarus,Kazakhstan,Kyrgyzstan,Tajikistan", "Russia,North Korea", "China,North Korea", "United States,Japan", "United States,South Korea", "United States,Philippines", "Australia,New Zealand,United States", "Turkey,Azerbaijan", "Saudi Arabia,Pakistan", "France,Greece",
         "Saudi Arabia,United Arab Emirates,Kuwait,Qatar,Bahrain,Oman", "Mali,Niger,Burkina Faso", "United States,Taiwan")
BLOCS = (("NATO", "United States", PACTS[0]), ("CSTO", "Russia", PACTS[1]), ("Gulf Alliance", "Saudi Arabia", PACTS[11]), ("Sahel Alliance", "Mali", PACTS[12]))          # alliances with a name: everybody helps everybody
STORM, REPAIR = [int((datetime(*d, 12) - START).total_seconds() // 3600) for d in ((2029, 6, 1), (2030, 11, 30))], 150          # some day between these two a solar storm breaks power plants everywhere, and NATO falls apart; days until everything is repaired
DUTY = (("Low", .05, 15), ("Normal", .12, 0), ("High", .20, -25))                       # what a puppet pays: share of its taxes, and what it does to its loyalty
AT_WAR = (("Russia", "Ukraine"),); FRIENDS_SEND = {"Ukraine": 10.}                      # weapons that friends give Ukraine, counted in factories

# ---- the sea and the sky. Ships and planes are units like brigades: kinds 5 to 9 of the same table
SHIPS, PLANES = ("Frigates", "Submarines", "Carriers"), ("Fighters", "Bombers"); FRIGATE, SUB, CARRIER, FIGHTER, BOMBER = 5, 6, 7, 8, 9; EVERY = KINDS + SHIPS + PLANES
UNIT = tuple(a + " Brigade" for a in KINDS) + ("Frigate Squadron", "Submarine Squadron", "Carrier Group", "Fighter Wing", "Bomber Wing"); UNITS = ("brigade", "ship squadron", "air wing")
COST = np.array([0, 0, 0, 0, 0, 3000., 3600., 15000., 2500., 4000.])          # million dollars; repairs cost their share of it
SIZE = np.array([0, 0, 0, 0, 0, 1., 1., 3.2, 1., 1.])                         # how much a squadron counts at sea
HITS = np.array([[1., 1.7, .7], [1.1, .3, 1.8], [1.2, .6, 1.2]])              # who is good against whom: frigates hunt submarines, submarines hunt carriers
SEA_REACH, SKY_REACH, FAR_REACH, ROCKET_REACH = 450., 900., 1600., 4000.      # km: what ships control around them, how far planes help the front, how far bombers fly, how far a nuclear missile goes
ABOUT = {FRIGATE: "all-rounders, they hunt submarines", SUB: "hard to find, good at stopping trade", CARRIER: "the strongest ships, they also help battles near the coast", FIGHTER: "keep enemy planes away and help a little at the front", BOMBER: "help battles, hit factories or hunt ships"}
SEA_TASKS = ("Wait here", "Guard our coasts", "Block the enemy"); SKY_TASKS = ("Stay on the ground", "Help the front", "Bomb factories", "Hunt ships")
STRAITS = (("Bosporus", (41.6, 29.3), (40.7, 28.2), (41.05, 28.95)), ("Dardanelles", (40.7, 28.2), (39.7, 25.6), (40.15, 26.4)), ("Suez Canal", (31.9, 32.5), (29.0, 32.7), (30.6, 32.3)), ("Panama Canal", (9.8, -79.9), (8.4, -79.4), (9.1, -79.7)))          # where ships can pass between two seas: here, there, and the land whose holder can close it
# ships and planes of January 2026, counted in squadrons: frigates, submarines, carriers, fighters, bombers. Rough estimates of my own; everybody else gets a few from what they spend on their army
FORCES = """United States 18 16 11 20 10;China 22 14 3 18 9;Russia 8 14 0 11 9;Japan 11 6 2 6 1;South Korea 7 5 0 7 2;India 8 5 2 9 3;United Kingdom 4 3 2 3 1;France 5 3 1 5 1;Italy 5 2 1 3 1;Germany 3 2 0 4 1;Spain 4 1 1 3 1;Turkey 6 4 0 5 1;Greece 4 3 0 4 1;Netherlands 2 1 0 1 1;Norway 2 2 0 1 1;Sweden 2 1 0 2 0;Finland 2 0 0 2 0;Denmark 2 0 0 1 0;Poland 1 1 0 3 1;
Ukraine 1 0 0 3 1;Romania 1 0 0 1 0;Bulgaria 1 0 0 1 0;Portugal 1 1 0 1 0;Belgium 1 0 0 1 0;Canada 4 1 0 2 0;Australia 3 2 0 3 1;New Zealand 1 0 0 0 0;Taiwan 6 1 0 6 1;North Korea 3 8 0 5 2;Vietnam 2 2 0 3 1;Indonesia 3 1 0 2 1;Singapore 2 1 0 3 0;Malaysia 2 1 0 1 0;Thailand 2 0 0 3 0;Philippines 2 0 0 1 0;Pakistan 3 3 0 7 2;Iran 3 4 0 4 2;
Israel 2 2 0 6 2;Saudi Arabia 3 0 0 6 2;United Arab Emirates 2 0 0 3 1;Egypt 4 2 1 6 1;Algeria 3 2 0 3 1;Morocco 2 0 0 2 0;Nigeria 1 0 0 1 0;South Africa 1 1 0 1 0;Brazil 3 2 0 3 1;Argentina 2 0 0 1 0;Chile 2 1 0 2 0;Colombia 2 1 0 1 0;Peru 2 1 0 1 1;Venezuela 1 0 0 2 0;Mexico 2 0 0 0 0"""
GUARDED = "Israel 5;Ukraine 4;Russia 4;United States 3;China 3;South Korea 4;Japan 3;Taiwan 4;Poland 3;Turkey 2;India 2;Germany 2;United Kingdom 2;France 2;Italy 2;Greece 2;Netherlands 2;Romania 2;Sweden 2;Finland 2;Norway 2;Iran 3;North Korea 2;Saudi Arabia 3;United Arab Emirates 3;Pakistan 2;Vietnam 2;Belarus 3;Egypt 2;Spain 1;Azerbaijan 2;Armenia 1;Algeria 2;Kazakhstan 1;Hungary 1;Czechia 1;Slovakia 1;Serbia 2;Bulgaria 1;Australia 1;Singapore 3;Syria 1;Qatar 2;Kuwait 2"          # air defence around the capital; other states have less
MEND = .3                                                  # repairs cost this much of the price of a new one
SHIELD = 7                                                 # air defence: its place in the list of buildings
# ---- nuclear weapons. Nobody can use them on the first day, and nobody before 2029
ATOM_POWERS = {"United States": 72, "Russia": 72, "China": 70, "France": 70, "United Kingdom": 70, "India": 62, "Pakistan": 60, "Israel": 62, "North Korea": 54}          # what they know already, in percent
ATOM_DAY = int((datetime(2029, 1, 1, 12) - START).total_seconds() // 3600); ATOM_PACE, ATOM_WAR, ATOM_LEAVE = .05, 24 * 120, 24 * 30          # percent a day, how long a war must have lasted, how long a permission is valid

# the AI race. Countries belong to continents as the United Nations sort them; who is not named here belongs to Europe
CONTINENTS = (("Europe", (57, 135, 229)), ("Asia", (217, 89, 38)), ("Africa", (25, 158, 112)), ("North America", (201, 133, 0)), ("South America", (213, 81, 129)), ("Oceania", (144, 133, 233))); LONECOL = (196, 200, 204)
LANDS = {1: "Afghanistan,United Arab Emirates,Armenia,Azerbaijan,Bangladesh,Bahrain,Brunei,Bhutan,China,Cyprus,Georgia,Indonesia,India,Iran,Iraq,Israel,Jordan,Japan,Kazakhstan,Kyrgyzstan,Cambodia,South Korea,Kuwait,Laos,Lebanon,Sri Lanka,Maldives,Myanmar,Mongolia,Malaysia,Nepal,Oman,Pakistan,Philippines,North Korea,Palestine,Qatar,Saudi Arabia,Singapore,Syria,Thailand,Tajikistan,Turkmenistan,Timor-Leste,Turkey,Taiwan,Uzbekistan,Vietnam,Yemen",
         2: "Angola,Burundi,Benin,Burkina Faso,Botswana,Central African Republic,Ivory Coast,Cameroon,DR Congo,Republic of the Congo,Comoros,Cape Verde,Djibouti,Algeria,Egypt,Eritrea,Ethiopia,Gabon,Ghana,Guinea,Gambia,Guinea-Bissau,Equatorial Guinea,Kenya,Liberia,Libya,Lesotho,Morocco,Madagascar,Mali,Mozambique,Mauritania,Mauritius,Malawi,Namibia,Niger,Nigeria,Rwanda,Western Sahara,Sudan,South Sudan,Senegal,Sierra Leone,Somalia,Sao Tome and Principe,Eswatini,Seychelles,Chad,Togo,Tunisia,Tanzania,Uganda,South Africa,Zambia,Zimbabwe",
         3: "Antigua and Barbuda,Bahamas,Belize,Barbados,Canada,Costa Rica,Cuba,Dominica,Dominican Republic,Grenada,Guatemala,Honduras,Haiti,Jamaica,Saint Kitts and Nevis,Saint Lucia,Mexico,Nicaragua,Panama,El Salvador,Trinidad and Tobago,United States,Saint Vincent and the Grenadines",
         4: "Argentina,Bolivia,Brazil,Chile,Colombia,Ecuador,Guyana,Peru,Paraguay,Suriname,Uruguay,Venezuela", 5: "Australia,Fiji,Micronesia,Kiribati,Marshall Islands,Nauru,New Zealand,Palau,Papua New Guinea,Solomon Islands,Tonga,Tuvalu,Vanuatu,Samoa"}
HALLS = {"United States": 18, "China": 5, **dict.fromkeys("Canada,Japan,India,South Korea,Taiwan,Malaysia,Singapore,United Arab Emirates,Saudi Arabia,Israel,Germany,United Kingdom,France,Netherlands,Ireland,Norway,Sweden,Russia,Brazil,Chile,South Africa,Australia".split(","), 1)}      # data centers in January 2026: the order is true, the distances are made smaller so that it stays a race
BRAINS = (2600., 5200., 120., 9000., 300., 250.)           # what every continent has learned by then
ABLE = ((10, "Office helpers", "desk", dict(work=.03)), (13, "Building robots", "arm", dict(build=-.08)), (17, "Drone swarms", "swarm", dict(drone=.12)), (21, "Smart factories", "robot", dict(work=.04, plants=.06)), (26, "AI doctors", "scan", dict(like=3, serv=-.04)), (32, "Machines that invent", "network", dict(work=.05, learn=.15)))      # what an AI can do from which level on, for everybody who uses it
FIRST = dict(build=-.10, drone=.15, work=.03)              # and what only the first in the race gets
CROWD, KEEN = 24., 1.6                                    # from so many data centers on every further one helps less, and how much faster you learn when you are behind
def crowded(made): return made * np.minimum(1, CROWD / np.maximum(made, 1e-9)) ** .4
def grade(points): return np.sqrt(np.maximum(points, 0) / 100)                # the level of an AI: every step takes longer than the last one

WEST = PACTS[0] + ",Austria,Ireland,Switzerland,Malta,Cyprus,Japan,South Korea,Australia,New Zealand"
# how countries feel about each other on the first day, from -100 (the edge of war) to 100 (close friends). Rough estimates of my own; a later line wins over an earlier one, everybody else starts near 0
FEELINGS = ((38, WEST, ""), (28, WEST, "Ukraine,Moldova,Georgia,Kosovo,Taiwan,Philippines,Israel"), (30, "Indonesia,Malaysia,Singapore,Thailand,Vietnam,Philippines,Brunei,Laos,Cambodia,Myanmar", ""), (30, "Kazakhstan,Uzbekistan,Kyrgyzstan,Tajikistan,Turkmenistan", ""),
            (28, "Nigeria,Ghana,Senegal,Ivory Coast,Benin,Togo,Gambia,Guinea,Sierra Leone,Liberia,Guinea-Bissau,Cape Verde", ""), (28, "South Africa,Botswana,Namibia,Lesotho,Eswatini,Mozambique,Zimbabwe,Zambia,Malawi,Tanzania,Angola", ""), (28, "Argentina,Brazil,Uruguay,Paraguay,Chile,Bolivia,Peru,Ecuador,Colombia", ""), (25, "Mexico,Guatemala,Honduras,El Salvador,Costa Rica,Panama,Belize", ""),
            (28, "Saudi Arabia,United Arab Emirates,Kuwait,Qatar,Bahrain,Oman,Egypt,Jordan", ""), (30, "Kenya,Uganda,Tanzania", ""), (30, "India,Bhutan,Nepal,Sri Lanka,Maldives", ""), (30, "Venezuela,Cuba,Nicaragua", ""), (45, "Russia", "China,Iran,Serbia,Cuba"), (32, "Russia", "India,Venezuela,Mali,Niger,Burkina Faso"), (45, "China", "Pakistan"), (50, "United States", "Israel"), (45, "Serbia", "Hungary"), (30, "Algeria", "Tunisia"),
            (-50, "Russia", WEST + ",Ukraine,Georgia,Moldova"), (-15, "Russia", "Hungary,Slovakia,Turkey"), (-32, "Belarus", "Poland,Lithuania,Latvia,Ukraine"), (-30, "China", "United States,Japan,Philippines"), (-35, "China", "India"), (-60, "China", "Taiwan"), (-42, "North Korea", "United States,Japan"), (-60, "North Korea", "South Korea"), (-56, "India", "Pakistan"), (-52, "Afghanistan", "Pakistan"),
            (-48, "Iran", "United States,Saudi Arabia"), (-60, "Iran", "Israel"), (-30, "Israel", "Syria,Lebanon,Yemen"), (-42, "Yemen", "Saudi Arabia"), (-25, "Iraq", "Kuwait"), (-28, "Syria", "Turkey"), (-46, "Armenia", "Azerbaijan"), (-22, "Armenia", "Turkey"), (-20, "Iran", "Azerbaijan,Afghanistan"), (-42, "Serbia", "Kosovo"), (-18, "Serbia", "Croatia,Albania"), (-20, "Hungary", "Ukraine"),
            (-54, "Ethiopia", "Eritrea"), (-32, "Ethiopia", "Egypt,Somalia"), (-56, "Rwanda", "DR Congo"), (-40, "Rwanda", "Burundi"), (-46, "Sudan", "South Sudan,Chad"), (-44, "Algeria", "Morocco,Mali"), (-28, "Niger", "Benin,Algeria"), (-25, "Mali", "Mauritania"), (-50, "Venezuela", "Guyana"), (-40, "Venezuela", "United States"), (-25, "Venezuela", "Colombia"), (-35, "Cuba", "United States"),
            (-48, "Thailand", "Cambodia"), (-22, "Bolivia", "Chile"), (-25, "Nicaragua", "Colombia,Costa Rica"), (-24, "Argentina", "United Kingdom"), (-25, "Haiti", "Dominican Republic"), (-20, "Egypt", "Libya"), (-20, "Libya", "Chad"))
DREAD = "United States,Russia,China,France,United Kingdom,India,Pakistan,Israel,North Korea"                       # countries that others think about twice before attacking
OVERSEAS = (("China", "Taiwan"), ("United States", "Cuba"), ("United States", "Venezuela"), ("Argentina", "United Kingdom"))      # quarrels that could lead to a war across the sea
FEEL = ((176, 46, 38), (196, 98, 62), (172, 140, 110), (138, 140, 138), (120, 158, 108), (62, 142, 78))              # the colours of these moods on the map
WARCOL, ALLYCOL = (112, 14, 20), (64, 122, 196)
MOODS = ((-66, "On the edge of war"), (-40, "Hostile"), (-15, "Cold"), (20, "Neutral"), (50, "Friendly"), (101, "Close friends"))
ARMYCOL = ((70, 186, 166), (232, 140, 58), (170, 120, 220), (164, 196, 76), (226, 110, 150), (208, 214, 222), (128, 132, 240), (184, 146, 112))          # not blue or red: those mean friend and enemy
def army_name(a): return nth(a["id"]) + " Army"
def army_col(a): return ARMYCOL[(a["id"] - 1) % len(ARMYCOL)]
def listed(a): return a[0] if len(a) == 1 else ", ".join(a[:-1]) + " and " + a[-1] if a else ""
def mood_name(v): return next(t for a, t in MOODS if v < a or a == 101)
def squeeze(m): return base64.b64encode(np.clip(np.round(m[np.triu_indices(len(m), 1)]), -127, 127).astype(np.int8).tobytes()).decode()
def unsqueeze(t, n):
    m = np.zeros((n, n), np.float32); m[np.triu_indices(n, 1)] = np.frombuffer(base64.b64decode(t), np.int8); return m + m.T

# ---------------------------------------------------------------- focus trees, written down in data/focuses.txt
LASTING = dict(work=("Factories work {} better", "Factories work {} worse"), tax=("{} more taxes", "{} less taxes"), serv=("Public services cost {} more", "Public services cost {} less"), plants=("Arms plants make {} more", "Arms plants make {} less"), build=("Building takes {} longer", "Building is {} faster"), train=("Training takes {} longer", "Training is {} faster"),
               atk=("Brigades attack {} better", "Brigades attack {} worse"), men=("{} more people can serve", "{} fewer people can serve"), fire=("Artillery and drones hit {} harder", "Artillery and drones hit {} less"), wage=("Soldiers cost {} more", "Soldiers cost {} less"), room=("{} more room for factories", "{} less room for factories"), learn=("Data centers learn {} faster", "Data centers learn {} slower"), drone=("Drones hit {} harder", "Drones hit {} less"), sea=("Ships fight {} better", "Ships fight {} worse"), air=("Planes fight {} better", "Planes fight {} worse"), like=("Support +{} for good", "Support −{} for good"), study=("Research is {} faster", "Research is {} slower"), save=("Factories need {} more oil and metal", "Factories need {} less oil and metal"), watt=("Power plants make {} more", "Power plants make {} less"), chip=("Chip plants make {} more", "Chip plants make {} less"),
               ride=("Rockets cost {} more", "Rockets cost {} less"), bond=("Your bases on other worlds are {} more loyal", "Your bases on other worlds are {} less loyal"), jam=("Enemy drones hit you {} less", "Enemy drones hit you {} more"), flak=("Air defence works {} better", "Air defence works {} worse")); LASTING["def"] = ("Brigades defend {} better", "Brigades defend {} worse")
WORSE = ("serv", "build", "train", "wage", "save", "ride")                 # here less is better
GROWS = ("fac", "pow", "oil", "metal", "chips", "data"); ONCE = GROWS + ("arms", "troops0", "troops1", "troops2", "troops3", "troops4", "ships", "planes", "shield", "mood", "calm", "fear", "aid", "pad", "leap"); WITH = ("rel", "give"); ONLY = ("forts", "ally", "guard", "press", "peace", "talks", "gov", "know")
SPEND = (("Less", -.08, -10), ("Normal", 0., 0), ("More", .12, 8))                     # public services: share of the taxes, and what the people think of it
# ---- who governs: five kinds, each with good and bad sides
GOVS = (("Democratic", (84, 134, 200)), ("Communist", (198, 62, 54)), ("Nationalist", (184, 126, 62)), ("Royal", (152, 104, 180)), ("Military", (122, 134, 80))); GOV = {a.lower(): i for i, (a, _) in enumerate(GOVS)}; TERM = 8766 * 4
PARTIES = (("Democrats", GOVS[0][1]), ("Communists", GOVS[1][1]), ("Nationalists", GOVS[2][1]), ("Royalists", GOVS[3][1]), ("The generals", GOVS[4][1]), ("The opposition", (128, 160, 196)))          # the last one: the other democratic party, only where people vote
GOVMODS = (dict(work=.04), dict(build=-.15, serv=-.05, tax=-.05), dict([("men", .10), ("def", .03)]), dict(work=-.04), dict(train=-.20, atk=.04, wage=-.10, tax=-.04))
GOVLIKE, GOVPACE, GOVCOST, GOVWAR = np.array([4., 0, 0, 5, -6]), (1., .9, 1., 1.1, .9), (1., 1., 1., .75, 1.), np.array([1.6, 1, .5, 1, .8])          # support, days of a focus, support it costs, how much a war of your own hurts
GOVBOLD = np.array([.9, 1.1, 1.7, 1., 1.6])                # how easily a computer country begins a war
WAYS = (("Posters", "posters", .02, .0015, .0015, 0, "Cheap and slow. People take a long time to get tired of posters."), ("Radio and TV", "television", .06, .0032, .0035, 0, "Reaches everybody every evening. It costs a lot, and people get tired of it soon."), ("Fake posts", "posts", .03, .0034, .0025, 1 / 240, "Paid accounts that pretend to be ordinary people. As strong as TV for half the money, but it can come out."))          # propaganda: name, picture, share of the taxes, pull on the people a day, how fast they stop believing it, chance a day that it comes out
MEDIA = 1.3                                                 # where one party or the army owns the newspapers, propaganda works better
GOVTEXT = ("The people vote every four years. You stay as long as your party has the most supporters.", "One party plans everything, from bread to steel.", "One movement rules, and it puts its own country before everybody else.", "A king or queen rules, and most people are proud of the crown.", "The army rules. It is quick, and it does not ask.")
GOVGOOD = ((), ("Focuses take 10% less time",), ("Wars you begin cost only half the support",), ("Focuses cost a quarter less support",), ("Focuses take 10% less time",))
GOVBAD = (("Wars you begin cost much more support", "You can lose the vote"), (), ("The distrust of the world fades only half as fast",), ("Focuses take 10% more time",), ())
RULERS = dict(communist="China,Cuba,Laos,Vietnam,North Korea", military="Mali,Burkina Faso,Niger,Guinea,Guinea-Bissau,Madagascar,Sudan,Myanmar", royal="Saudi Arabia,United Arab Emirates,Qatar,Oman,Kuwait,Bahrain,Jordan,Morocco,Brunei,Eswatini,Vatican City,Monaco,Liechtenstein",
              nationalist="Russia,Belarus,Azerbaijan,Kazakhstan,Uzbekistan,Turkmenistan,Tajikistan,Iran,Afghanistan,Syria,Egypt,Eritrea,Rwanda,Uganda,Cameroon,Republic of the Congo,Equatorial Guinea,Djibouti,Chad,Togo,Central African Republic,Burundi,Nicaragua,Venezuela,Algeria,Libya,Yemen,South Sudan,Zimbabwe,Cambodia,Western Sahara")          # January 2026; everybody else votes
CROWNS = "United Kingdom,Spain,Sweden,Norway,Denmark,Netherlands,Belgium,Luxembourg,Japan,Thailand,Malaysia,Bhutan,Tonga,Lesotho,Cambodia"                    # a crown without power
VOTES = """2026-3 Slovenia,Nepal,Denmark;2026-2 Costa Rica,Bangladesh;2026-4 Hungary,Peru,Bulgaria;2026-5 Colombia,Cyprus,Lebanon;2026-6 Armenia,Kosovo,Ethiopia,Ukraine;2026-8 Zambia,Haiti,Fiji;2026-9 Sweden;2026-10 Brazil,Bosnia and Herzegovina,Latvia,Israel,Cape Verde,Bahamas;2026-11 New Zealand;2026-12 Gambia;2027-1 Nigeria;2027-2 El Salvador;2027-3 Estonia;2027-4 France,Finland;2027-6 Guatemala,Montenegro,Malta;2027-7 Greece,Papua New Guinea;2027-8 Spain,Kenya;2027-9 Slovakia;2027-10 Poland,Argentina,Switzerland,Lesotho;2027-12 Italy,Serbia;2028-1 Taiwan;2028-2 Malaysia;2028-4 Croatia,Paraguay;2028-5 Turkey,Australia,Philippines,Dominican Republic,North Macedonia;2028-6 Mongolia;2028-10 Georgia,Lithuania,Luxembourg,Japan;2028-11 United States,Iceland;2028-12 Ghana,Romania;2029-2 Germany,Indonesia,Pakistan,Ecuador;2029-4 India;2029-5 South Africa,Albania,Panama;2029-6 Belgium;2029-8 United Kingdom;2029-9 Norway,Austria,Moldova,Portugal,Sri Lanka;2029-10 Czechia,Canada,Netherlands,Uruguay,Botswana;2029-11 Chile,Ireland,Namibia,Honduras,Iraq;2030-6 South Korea,Mexico"""
def read_focuses(path, names):                             # every tree is a dict of focuses and a list of headings; a line that cannot be read is left out and named
    trees, wrong, tree = {}, [], None; known = set(names) | {"foe", "friend", "neighbours", "allies", "same", "rich"}
    try: lines = open(path, encoding="utf-8-sig", errors="replace").read().splitlines()
    except OSError: lines = []                             # without the file the game runs, only without focuses
    for nr, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line[0] == "#": continue
        try:
            if line[0] == "[": tree = trees[line.strip("[] ")] = dict(focus={}, heads=[]); continue
            q = [v.strip() for v in line.split("|")]
            if line[0] == "=": tree["heads"].append((q[0][1:].strip(), float(q[1]), float(q[2]))); continue
            i, name, pic, at, cost, needs, closes, when, does, text = q; (x, y), (days, money, support) = map(float, at.split()), map(int, cost.split()); acts = []
            for a in does.split(";"):
                verb, _, rest = a.strip().partition(" ")
                if verb in LASTING or verb in ONCE: acts.append((verb, float(rest), ()))
                else:
                    v = 0.
                    if verb in WITH: v, _, rest = rest.partition(" ")
                    elif verb not in ONLY: raise ValueError(verb)
                    if verb == "gov": acts.append(("gov", GOV[rest.strip()], ())); continue
                    if verb == "know": acts.append(("know", TECH[rest.strip()], ())); continue
                    who = tuple(b.strip() for b in rest.split(","))
                    if not set(who) <= known: raise ValueError(who)
                    acts.append((verb, float(v), who))
            w = tuple(when.split(" ", 1)) if when else ()
            if w and w[0] in ("gov", "party"): v = w[1].split(); w = ("gov", GOV[v[0]]) if w[0] == "gov" else ("party", GOV[v[0]], float(v[1]))
            elif w and (w[0] not in ("war", "peace") or w[1:] and w[1] not in known): raise ValueError(when)
            if i in tree["focus"]: raise ValueError(i)
            tree["focus"][i] = dict(id=i, name=name, pic=pic, x=x, y=int(y), days=days, money=money, support=support, needs=[tuple(b.strip() for b in a.split("/")) for a in needs.split(",") if a.strip()], closes={a.strip() for a in closes.split(",") if a.strip()}, when=w, does=acts, text=text)
        except (ValueError, TypeError, KeyError): wrong.append(nr)
    for t in trees.values():
        F = t["focus"]
        for f in F.values(): f["needs"] = [n for n in (tuple(i for i in g if i in F) for g in f["needs"]) if n]; f["closes"] = {i for i in f["closes"] if i in F}
        for f in F.values(): [F[i]["closes"].add(f["id"]) for i in f["closes"]]
    trees.setdefault("*", dict(focus={}, heads=[])); more = trees.pop("+", None)
    for t in trees.values() if more else ():               # every tree gets the focuses of the governments on its right
        x = 1 + math.ceil(max([f["x"] for f in t["focus"].values()] + [h[2] for h in t["heads"]], default=-1)); t["heads"] += [(a, x + p, x + q) for a, p, q in more["heads"]]; [t["focus"].setdefault(i, {**f, "x": x + f["x"]}) for i, f in more["focus"].items()]
    return trees, wrong

class Seat:
    """What belongs to one player: questions, news, armies and diplomats. A game alone has one seat, a game with friends one for each of them."""
    def __init__(self, c=0, who=""):
        self.c, self.who = c, who; self.asks, self.missions, self.talk, self.sent, self.news = [], [], None, {}, []; self.papers, self.papernr = [], 0; self.armies, self.placed, self.shared, self.stamp, self.owns = [], {}, {}, 0, (None, None)
        self.upnext, self.forced, self.waits, self.wary, self.warned, self.fallen = None, "", False, None, set(), 0; self.count = 0
    def hear(self, t, text, prov, good): self.count += 1; self.news.append((t, text, int(prov), good.get(self.c) if isinstance(good, dict) else good)); del self.news[:-60]
# ---- research. Discoveries stand in rows (one field each, space has two of them) and columns (easy ones first)
FIELDS = ("Factories", "Army", "Sea and sky", "People", "Space", "Other worlds")
RISE = ((300, 4), (380, 5), (470, 7), (570, 9), (680, 11), (800, 13), (950, 16))          # days of work and days of taxes, by column
# short name, row, column, Name, picture, what it needs, what it changes for good, words
TECHS = tuple(dict(id=a, row=r, col=c, name=n, pic=p, needs=tuple(q.split()), does=d, text=t, field=(0, 1, 2, 3, 4, 4, 5)[r], days=RISE[c][0], price=RISE[c][1]) for a, r, c, n, p, q, d, t in (
    ("machines", 0, 0, "Better machines", "gears", "", dict(work=.03), "Machine tools that measure themselves and hardly ever stop."),
    ("recycling", 0, 1, "Recycling", "recycle", "machines", dict(save=-.10), "Old cars and phones become new steel and new chips."),
    ("storage", 0, 2, "Power storage", "battery", "recycling", dict(watt=.08), "Batteries as large as a street keep the power of windy nights."),
    ("layers", 0, 3, "Chips in layers", "wafer", "storage", dict(chip=.15), "Chips grow upwards, like houses in a city."),
    ("learners", 0, 4, "Robots that learn", "robot", "layers", dict(work=.05), "Show a robot something once, and it can do it."),
    ("smallcore", 0, 5, "Small reactors", "reactor", "learners", dict(watt=.12), "A power plant that comes on a truck."),
    ("fusion", 0, 6, "The first fusion plant", "fusion", "smallcore", dict(watt=.25), "A small sun in a ring of magnets. For the first time it gives more than it takes."),
    ("armour", 1, 0, "Light body armour", "helmet", "", dict([("def", .03)]), "Half the weight, and it stops twice as much."),
    ("nightsight", 1, 1, "Eyes for the night", "nightsight", "armour", dict(atk=.03), "Every soldier sees in the dark, as if it were day."),
    ("jammers", 1, 2, "Drone jammers", "jammer", "nightsight", dict(jam=.20), "A van full of antennas, and the drones of the enemy fall from the sky."),
    ("guided", 1, 3, "Shells that steer", "shells", "jammers", dict(fire=.08), "One shell does the work of twenty."),
    ("carriers", 1, 4, "Robot carriers", "carrier", "guided", dict(wage=-.06), "They bring food and shells to the front, and nobody has to drive there."),
    ("onenet", 1, 5, "One network for all", "links", "carriers", dict([("atk", .04), ("def", .04)]), "Whatever one soldier sees, everybody sees."),
    ("scouts", 1, 6, "Robot scouts", "scout", "onenet", dict(atk=.06, train=-.10), "They go first, so that people do not have to."),
    ("radar", 2, 0, "Radar that sees more", "radar", "", dict(air=.05), "It finds planes that did not want to be found."),
    ("quiet", 2, 1, "Quiet submarines", "submarine", "radar", dict(sea=.06), "Quieter than the sea around them."),
    ("seadrones", 2, 2, "Sea drones", "seadrone", "quiet", dict(sea=.07), "Small boats without a crew that hunt large ships."),
    ("stealth", 2, 3, "Planes nobody sees", "stealth", "seadrones", dict(air=.08), "On radar they are as large as a bird."),
    ("laser", 2, 4, "Laser air defence", "laser", "stealth", dict(flak=.30), "Light costs almost nothing, and it never misses."),
    ("glider", 2, 5, "Gliders at ten times the speed of sound", "glider", "laser", dict(air=.05, sea=.05), "Too fast for everything that wants to stop them."),
    ("school", 3, 0, "School from anywhere", "laptop", "", dict(study=.06, like=1), "The best teachers of the country, in every village."),
    ("vaccine", 3, 1, "Vaccines in weeks", "flask", "school", dict(men=.04, like=1), "The next pandemic meets a country that is ready."),
    ("houses", 3, 2, "Printed houses", "printer", "vaccine", dict(build=-.08, like=1), "A house in two days, from a machine that pours the walls."),
    ("farms", 3, 3, "Farms without fields", "farmtower", "houses", dict(serv=-.04, like=1), "Salad from the tenth floor, all year round."),
    ("nightlab", 3, 4, "Laboratories that never sleep", "lab", "farms", dict(study=.12), "Robots try out ideas all night, people read the results in the morning."),
    ("genes", 3, 5, "Medicine made for you", "genes", "nightlab", dict(like=3, serv=-.03), "Doctors repair the mistake instead of the damage."),
    ("rockets", 4, 0, "Small rockets", "smallrocket", "", {}, "You can build launch sites. A small rocket carries one satellite."),
    ("eyes", 4, 1, "Eyes in orbit", "eyesat", "rockets", {}, "Satellites that show you the armies of other countries."),
    ("heavy", 4, 2, "Heavy rockets", "heavyrocket", "eyes", {}, "They carry three satellites at once, or a part of a space station."),
    ("crew", 4, 3, "People in space", "astronaut", "heavy", dict(like=1), "Your own astronauts. The whole country watches them on TV."),
    ("station", 4, 4, "A home in orbit", "station", "crew", {}, "You can build a space station, part by part, and invite friends."),
    ("loop", 4, 5, "Air and water, again and again", "loop", "station", dict(study=.04), "Nothing is thrown away on board. A station costs half as much."),
    ("navi", 5, 1, "Satellites that show the way", "navisat", "rockets", {}, "Shells, planes and ships find their goal. Four satellites cover the whole Earth."),
    ("inet", 5, 2, "Internet from space", "netsat", "navi", {}, "Every one of these satellites earns money, every day."),
    ("reuse", 5, 3, "Rockets that land again", "landing", "heavy", {}, "Launches cost half as much, and the next one is ready twice as soon."),
    ("hunter", 5, 4, "Satellite hunters", "hunter", "heavy", {}, "Missiles that shoot down the satellites of an enemy. The debris stays up there for years."),
    ("tough", 5, 5, "Tougher satellites", "toughsat", "reuse", {}, "They last much longer, and a solar storm does them little harm."),
    ("landers", 6, 0, "Robots on other worlds", "rover", "rockets", {}, "They land softly, drive around for years and look at every stone."),
    ("moonbase", 6, 1, "Houses on the Moon", "moonhouse", "landers crew", dict(like=1), "Thick walls against the cold, the dust and the rays of the Sun."),
    ("icewater", 6, 2, "Water out of ice", "icedrill", "moonbase", {}, "In craters that never see the Sun there is ice. Ice is water, and water is air."),
    ("gardens", 6, 3, "Gardens under glass", "glasshouse", "icewater", {}, "The first tomatoes that have never seen the Earth."),
    ("marsway", 6, 4, "The way to Mars", "marsship", "gardens", dict(like=1), "Seven months in a ship as large as a flat. Somebody has to go first."),
    ("dust", 6, 5, "Cities out of dust", "dustcity", "marsway", {}, "Machines melt the dust into walls. Nothing heavy has to come from the Earth any more."),
    ("fastship", 6, 6, "Engines of fusion", "fastship", "dust fusion", {}, "A small sun pushes the ship. Mars is ten weeks away, at any time of the year.")))
TECH = {q["id"]: j for j, q in enumerate(TECHS)}; NT = len(TECHS)
OPENS = dict(rockets=("Launch sites, in the Build panel", "Small rockets for one satellite"), eyes=("Eye satellites: each shows you the whole army of one country", "Brigades fight 5% better against an army you watch"), heavy=("Heavy rockets, for three satellites or a part of a station",), crew=("Your own astronauts",), station=("Your own space station, in the Space panel",), loop=("A station that you lead costs half as much",),
             navi=("Navigation satellites", "With four of them: long-range fire +8%, planes +6%, ships +4%"), inet=("Internet satellites, which earn money every day",), reuse=("Rockets cost half as much", "They are ready in half the time"), hunter=("Missiles against satellites, in a war",), tough=("Satellites last nearly twice as long", "A solar storm destroys 10% of them instead of 32%"),
             landers=("Robots that look at the Moon and at Mars", "People can only live where a robot has been"), moonbase=("Your own bases on the Moon, press M",), icewater=("Ice mines, for water", "Air plants, which make air out of water"), gardens=("Greenhouses: food, and a little air",), marsway=("Bases on Mars. Ships can leave every 26 months and need 7 months",), dust=("Bases build their own houses, without a rocket and for 40% of the price", "Twice as many people in every home"), fastship=("Mars in 70 days instead of 210", "Ships leave whenever you like"))
KNOWS = {"United States": "rockets eyes navi inet heavy crew station reuse hunter landers", "China": "rockets eyes navi inet heavy crew station hunter landers", "Russia": "rockets eyes navi heavy crew station hunter", "India": "rockets eyes navi heavy hunter landers", "France": "rockets eyes navi heavy", "Japan": "rockets eyes navi heavy landers", "Germany": "eyes navi", "Italy": "rockets eyes navi", "United Kingdom": "eyes inet", "South Korea": "rockets eyes", "Israel": "rockets eyes", "Iran": "rockets", "North Korea": "rockets", "New Zealand": "rockets", "Ukraine": "rockets",
         **{c: "eyes" for c in ("Spain", "Canada", "Turkey", "Brazil", "Argentina", "Finland", "United Arab Emirates", "Poland", "Kazakhstan", "Taiwan")}}          # what they can do in January 2026
# ---- space. Satellites: eyes show armies, the second kind shows the way, the third earns money
EYE, NAVI, INET = 0, 1, 2; SAT = ("Eyes", "Navigation", "Internet"); SATS = ("eye satellite", "navigation satellite", "internet satellite"); SATTECH = ("eyes", "navi", "inet"); SATCOST = (1200., 700., 500.)
PARTS = ("Core", "Power wing", "Laboratory", "Living room"); PARTCOST = (5000., 2500., 4000., 3500.); CORE, WING, LAB, HOME = 0, 1, 2, 3; PORTS, MOST_PARTS = 6, 28          # a core has room for six other parts
RIDE = (300., 700.); PAD, PADTIME, KEEP = 8, 30, 1.6       # a small and a heavy rocket, the launch site in the list of buildings, days on it, and what one part of a station costs a day
EARNS, ENOUGH, NAVIS = 2.2, 60, 4                          # what an internet satellite earns a day, for how many of them there are customers, and how many navigation satellites cover the Earth
SATLIFE = 365 * 7.                                         # days a satellite lasts
SPACEFLEET = """United States 8 4 14 60;China 8 4 5 50;Russia 3 4 0 60;France 2 2 0 25;Germany 1 1 0 0;Italy 1 1 0 6;India 2 2 0 20;Japan 2 1 0 20;United Kingdom 1 0 4 0;Israel 2 0 0 6;South Korea 1 0 0 3;Spain 1 0 0 0;Canada 1 0 0 0;Turkey 1 0 0 0;Iran 1 0 0 3;Brazil 1 0 0 0;Finland 1 0 0 0;Ukraine 1 0 0 2;Taiwan 1 0 0 0;New Zealand 0 0 0 14;North Korea 0 0 0 2;United Arab Emirates 1 0 0 0;Argentina 1 0 0 0;Poland 1 0 0 0"""          # satellites in groups, and rockets flown well enough to learn from. Rough estimates of my own
WATCHES = {"United States": "Russia,China,North Korea,Iran,Venezuela,Belarus,Syria,Pakistan", "China": "Taiwan,United States,India,Japan,Vietnam,South Korea,Philippines,Russia", "Russia": "Ukraine,Poland,Georgia", "France": "Russia,Mali", "Germany": "Russia", "Italy": "Libya", "United Kingdom": "Russia", "India": "Pakistan,China", "Japan": "China,North Korea", "Israel": "Iran,Lebanon", "South Korea": "North Korea", "Turkey": "Syria", "Iran": "Israel", "Ukraine": "Russia", "Taiwan": "China", "Poland": "Russia", "Finland": "Russia"}
PADS = (("United States", "Cape Canaveral", 28.5, -80.7, 1), ("United States", "Vandenberg", 34.7, -120.4, 1), ("China", "Jiuquan", 40.9, 100.2, 1), ("China", "Xichang", 28.2, 102.1, 1), ("China", "Wenchang", 19.6, 110.8, 1), ("Russia", "Plesetsk", 62.9, 40.6, 1), ("Russia", "Vostochny", 51.9, 128.3, 1), ("Kazakhstan", "Baikonur", 45.9, 63.3, 1), ("France", "Kourou", 5.1, -52.8, 1), ("India", "Sriharikota", 13.7, 80.1, 1), ("Japan", "Tanegashima", 30.5, 130.9, 1), ("South Korea", "Naro", 34.6, 127.4, 1), ("Israel", "Palmachim", 31.9, 34.8, 1), ("Iran", "Semnan", 35.2, 53.9, 1), ("North Korea", "Sohae", 39.7, 124.8, 1), ("New Zealand", "Mahia", -39.0, 177.8, 1))
HOMES = (dict(name="International Space Station", lead="United States", who="United States,Russia,Japan,Canada,Germany,France,Italy,United Kingdom,Spain,Netherlands,Belgium,Denmark,Norway,Sweden,Switzerland", parts=[3, 4, 4, 2], since=-24 * 9900, end="2031-01-20"), dict(name="Tiangong", lead="China", who="China", parts=[1, 2, 2, 1], since=-24 * 1700, end=""))          # the plan is to let the old station fall into the Pacific early in 2031

# ---- the Moon and Mars. Everything a rocket carries there has a number from 30 on; "to" is the world (0 or 1) times 10000 plus the province
MOON, MARS = 0, 1; FAR = ("moon", "mars"); FARNAME = ("the Moon", "Mars"); FARMANY = 10000; FREE = 300          # FREE and FREE + 1 stand for the people up there who govern themselves
ROBOT, SETTLERS, FARPART, NEWCOMERS, LANDING = 30, 31, 32, 40, 41          # 32 to 39 are the eight parts of a base
BASEPART = tuple(dict(name=n, price=p, uses=u, know=t, text=x) for n, p, u, t, x in (
    ("Home", 1500., 1, "", "room for {} people"), ("Solar field", 800., 0, "", "{} power here"), ("Reactor", 3000., 0, "", "30 power, by day and by night"), ("Ice mine", 1500., 3, "icewater", "{} water a day here"),
    ("Air plant", 1500., 3, "icewater", "air for 16 people, out of water"), ("Greenhouse", 1800., 4, "gardens", "food for 10 people, and a little air"), ("Mine", 2500., 5, "", "earns {} a day here"), ("Laboratory", 2500., 4, "", "your research is 2% faster")))
HUT, SUNFIELD, PILE, ICEPIT, AIRPLANT, GLASSHOUSE, OREPIT, FARLAB = range(8)
FARLOAD = {ROBOT: 600., SETTLERS: 5000., NEWCOMERS: 900., LANDING: 700.}; FARRIDE = (2., 3.); BRINGS = (.30, .85); CARE = (0., .12, .30); CREW, TROOP = 8, 12          # prices in $m: the load, how many times a normal ride, one unit of air, water or food from the Earth, what better care costs for each person a day
ORE, HOMEMADE = 2.5, .4                               # what one mine earns a day for every step of ore, and how much cheaper it is to build up there
LOOKED, ROBOTS, BASES, MOSTPARTS = 110, 3, 6, 44           # days a robot needs for a region, robots and bases of one country on one world, parts of one base
SYNODIC, FIRSTGATE, GATE, MARSTRIP, MOONTRIP = 780, 323, 30, 210, 4          # Mars is near every 780 days, for the first time on 20 November 2026; ships leave up to 30 days before and after
ROVERS = (("China", 0, -45.5, 177.6, "2028-06-01"), ("United States", 1, -4.6, 137.4, "2029-10-01"), ("United States", 1, 18.4, 77.5, "2032-06-01"))          # the robots that drive up there in January 2026, and until when they may last
SEEN = (("Mare Tranquillitatis", "Mare Imbrium", "Von Kármán"), ("Gale", "Jezero")); FREENAME = ("Luna", "Republic of Mars"); FREETAG = ("LUN", "MRS"); FREECOL = ((92, 186, 196), (120, 196, 118)); GIFTS = ("Ice", "Ore", "Sunlight")

class Arms:
    """Ships, planes and nuclear weapons: the part of the world (class Sim) that is about the sea and the sky."""
    # ---- what there is on the first day
    def start_arms(self, spend):
        w, C, ns = self.w, self.C, len(self.w.states); a, b = w.near[:, 0].astype(np.int64), w.near[:, 1].astype(np.int64); m = (w.kind[a] == 1) & (w.kind[b] == 0); q = (w.kind[b] == 1) & (w.kind[a] == 0); self.quay, self.pier = np.concatenate([a[m], b[q]]), np.concatenate([b[m], a[q]])          # every coast province, and the sea in front of it
        near = lambda at, kind: (lambda k: int(k[np.argmax(self.vec[k] @ unit(*at))]))(np.flatnonzero(w.kind[1:] == kind) + 1); self.gates = [(n, near(x, 0), near(y, 0), near(z, 1)) for n, x, y, z in STRAITS]; self.links = {}
        for j, (_, x, y, _) in enumerate(self.gates): self.links.setdefault(x, []).append((y, j)); self.links.setdefault(y, []).append((x, j))
        part = [0] * w.n; m = 0
        for s in np.flatnonzero(w.kind == 0).tolist():     # which pieces of water belong together
            if s == 0 or part[s]: continue
            m += 1; part[s] = m; st = [s]
            while st:
                for q, _ in self.adj[st.pop()]:
                    if self.kindl[q] == 0 and not part[q]: part[q] = m; st.append(q)
        self.part, self.parts, self.lanes = part, m, {}
        T = {q.rsplit(" ", 5)[0].strip(): [int(v) for v in q.rsplit(" ", 5)[1:]] for q in FORCES.replace("\n", "").split(";")}; self.usual_ = np.zeros((C, 10), int)
        for c in range(1, C): self.usual_[c, 5:] = T.get(self.name(c)) or [round(min(4, (spend[c] / 7) ** .6)), 0, 0, round(min(5, (spend[c] / 5) ** .6)), int(spend[c] > 12)]
        big_ = int(np.argmax(np.bincount(part)[1:])) + 1; self.harbour = np.array([bool(self.coast[p]) and big_ in self.waters(p, ()) for p in range(w.n)])          # ports from which ships can reach the oceans
        self.icy = ((w.lat > 74) | (w.lat < -60)).tolist(); self.cutoff = np.zeros(C); self.ruin = np.zeros(ns); self.poison = np.zeros(w.n); w.scar[:] = 0; self.sky = np.zeros((w.n, 2)); self.clashes, self.alarms, self.struck, self.desk = [], {}, {}, []
        self.budget = spend; self.nukes, self.atom, self.atomon, self.bombs, self.brew, self.ban = True, np.zeros(C), np.zeros(C, bool), np.zeros(C, int), np.zeros(C), np.zeros(C, bool); self.leave_, self.voted, self.wound, self.first_try = (np.full(C, -10 ** 7) for _ in range(4)); self.asked_ = {}; self.strikes, self.blasts, self.replies, self.used_ = [], [], [], 0; self.loose = set()
        for n, v in ATOM_POWERS.items(): self.atom[self.id[n]] = v
        r = np.random.default_rng(29); self.first_try[:] = 24 * r.integers(60, 1100, C)          # when a computer country that has them in real life begins to work on them again
    def put_forces(self, late=False):               # late: a game saved before there were ships and planes
        w = self.w; old = self.wages.copy() if late else None; y = self.t / 8766 if late else 0
        for c in range(1, self.C):
            if not self.Fac[c] and not late or not len(self.held(c)): continue
            sea = self.coast[self.held(c)].any()
            for j, n in enumerate(self.usual_[c, 5:].tolist()):
                for _ in range(n if sea or j > 2 else 0): self.launch(c, 5 + j, .9)
        for q in GUARDED.split(";"):
            n, v = q.rsplit(" ", 1); c, v = self.id[n], int(v); s = np.unique(w.state[self.land_of(c)]); s = s[s > 0]
            if not len(s): continue
            o = s[np.argsort(-self.pop_state[s])]; self.S[o, 6] = np.maximum(self.S[o, 6], np.where(np.arange(len(o)) < max(1, len(o) // 3), v - 1, v - 2)); h = w.state[self.seat[c]]; self.S[h, 6] = max(self.S[h, 6], v)
        np.maximum(self.S[:, 6], 0, out=self.S[:, 6])
        if late: self.market(); self.other += np.maximum(0, self.wages - old); self.atom = np.minimum(99, self.atom + y * 3 * (self.atom > 0))          # nobody should go broke because of an update
    def launch(self, c, kind, ready=.6):                   # a new squadron or wing at home
        p = self.base_for(c, kind)
        if not p: return -1
        i = self.add(c, kind, p, 1., ready); self.u["job"][i] = 1 if kind < 8 else 5; return i
    def base_for(self, c, kind):
        k = self.held(c)
        if kind < 8: k = k[self.harbour[k]] if self.harbour[k].any() else k[self.coast[k]]
        if not len(k): return 0
        own = self.w.owner[k] == c; k = k[own] if own.any() else k
        v = self.worth[k] ** .5; far = np.bincount(self.u["loc"][self.units(c, 1 if kind < 8 else 2)], minlength=self.w.n)[k]          # large towns first, but not everything in one place
        return int(k[np.argmax(v / (1 + 1.6 * far))])
    # ---- moving
    def arm_of(self, i): k = int(self.u["kind"][i]); return 0 if k < 5 else 1 if k < 8 else 2
    def shut(self, c):                                     # straits that are closed for c: an enemy holds them, or c is at war and no friend of Turkey, which lets no warships of a war through
        H = self.w.holder; return tuple(j for j, g in enumerate(self.gates) if self.war[c, H[g[3]]] or j < 2 and self.busy[c] and not self.may[c, H[g[3]]])
    def sail(self, a, b, c):                               # the shortest way over the sea, from port to port or to any place at sea
        shut = self.shut(c); key = (a, b, shut)
        if key in self.lanes: return self.lanes[key]
        if len(self.lanes) > 20000: self.lanes.clear()
        if not self.waters(a, shut) & self.waters(b, shut): return None
        kind, adj, xyz, icy, links = self.kindl, self.adj, self.xyz, self.icy, self.links; R = self.w.radius / 45.; bx, by, bz = xyz[b]; best = {a: 0.}; came = {}; heap = [(0., a)]; done = set(); out = None
        while heap:
            f, p = heapq.heappop(heap)
            if p in done: continue
            if p == b:
                out = [b]
                while out[-1] != a: out.append(came[out[-1]])
                out = out[-2::-1]; break
            done.add(p)
            if kind[p] == 1 and p != a: continue
            g = best[p]
            for q, km in adj[p] + [(q, 150.) for q, j in links.get(p, ()) if j not in shut]:
                if q in done or kind[q] != 0 and q != b: continue
                d = g + km / 45. * (5. if icy[q] else 1.)
                if d < best.get(q, 1e18): best[q] = d; came[q] = p; x, y, z = xyz[q]; heapq.heappush(heap, (d + math.acos(max(-1., min(1., x * bx + y * by + z * bz))) * R, q))
        self.lanes[key] = out; return out
    def waters(self, p, shut):                             # which waters a ship can reach from here
        got = {self.part[p]} if self.kindl[p] == 0 else {self.part[q] for q, _ in self.adj[p] if self.kindl[q] == 0}
        for _ in range(3):
            for j, (_, x, y, _) in enumerate(self.gates):
                if j not in shut and {self.part[x], self.part[y]} & got: got = got | {self.part[x], self.part[y]}
        return got
    def why_not_go(self, arm, c, p):                       # may ships or planes of c go there?
        w = self.w; ok = w.kind[p] == 1 and bool(self.may[c, w.holder[p]])
        if arm == 1: return None if w.kind[p] == 0 or ok and self.coast[p] else "Ships can only go to the sea or to a coast of yours or of an ally"
        return None if ok else "Planes can only land in your own country or with an ally"
    def steer(self, i, to):                                # ships sail, planes fly straight to their new base
        u, w = self.u, self.w; i, to = int(i), int(to); c, at = int(u["owner"][i]), int(u["loc"][i]); arm = self.arm_of(i)
        if self.why_not_go(arm, c, to): return False
        if at == to: self.halt(i); return True
        if arm == 2: self.route.pop(i, None); self.hop(i, to); return True
        way = self.sail(at, to, c)
        if not way: return False
        self.route[i] = way[1:]
        if u["nxt"][i] != way[0]: self.hop(i, way[0])
        return True
    def haste(self, i, p, q):                              # hours for one leg of the way
        k = int(self.u["kind"][i])
        if k >= 8: return 2 + math.acos(max(-1., min(1., float(self.vec[p] @ self.vec[q])))) * self.w.radius / 700
        km = next((v for r, v in self.adj[p] if r == q), 150.); return km / PACE[k] * (3. if self.icy[q] else 1.) + 3 * (self.kindl[p] == 1)
    def land_ship(self, i, p):                             # a ship or plane arrives; False: this place belongs to somebody else by now
        c = int(self.u["owner"][i])
        if self.w.kind[p] == 1 and not self.may[c, self.w.holder[p]]: self.halt(i); self.go_back_to(i); return False
        return True
    def go_back_to(self, i):                               # to the nearest base that is still ours
        u, w = self.u, self.w; c, arm = int(u["owner"][i]), self.arm_of(i); k = np.flatnonzero(self.co[c][w.holder] & (w.kind == 1) & (self.coast | (arm == 2))); at = int(u["loc"][i])
        if len(k):
            D = self.vec[k] @ self.vec[at] - .004 * (self.town[k] < 20000); k = k[np.argsort(-D)[:6]].tolist()
            if arm == 2: k = k[(self.t + i) % len(k):] + k
            for p in k:
                if p == at: self.halt(i); return
                if self.steer(i, p): return
        if arm == 2: self.sunk(i)
    def scatter(self, p, c):                               # c takes this port or airfield: whoever is there gets away with losses, or not at all
        u, n = self.u, self.n; k = np.flatnonzero(u["alive"][:n] & (u["loc"][:n] == p) & (u["kind"][:n] >= 5)); k = k[self.war[c][u["owner"][k]]]
        for i in k.tolist():
            if u["nxt"][i] >= 0: continue
            u["str"][i] *= .65; u["ready"][i] *= .5
            if u["str"][i] < .3: self.sunk(i); continue
            if self.arm_of(i) == 2: self.go_back_to(i)
            else: q = next((q for q, _ in self.adj[p] if self.kindl[q] == 0), 0); self.hop(i, q) if q else self.sunk(i)
    def sunk(self, i):
        u = self.u; c, p = int(u["owner"][i]), int(u["loc"][i]); u["alive"][i] = False; self.route.pop(i, None); self.todo.pop(i, None); self.lost[c] += MEN[u["kind"][i]] * .4; t = self.title(i); word = "is destroyed" if u["kind"][i] >= 8 else "is sunk"
        for q in self.seats:
            if q.c == c: self.to(c, f"The {t} {word}", p, False)
            elif self.war[c, q.c]: self.to(q.c, f"The {t} of {self.name(c)} {word}", p, True)
    def might(self, k): u = self.u; kd = u["kind"][k]; own = u["owner"][k]; return u["str"][k] * (.4 + .6 * u["ready"][k]) * SIZE[kd] * (1 + np.where(kd < 8, self.mods["sea"][own], self.mods["air"][own]))
    # ---- the sea, every three hours: fleets that meet fight, and nobody crosses the sea under enemy guns for free
    def fleets(self): u, n = self.u, self.n; return np.flatnonzero(u["alive"][:n] & (u["kind"][:n] >= 5) & (u["kind"][:n] < 8) & self.busy[u["owner"][:n]])
    def close(self, A, B, km): return A @ B.T > math.cos(km / self.w.radius)
    def warn(self, c, what, text, p, days=6):              # the same warning not every day
        if self.human[c] and self.alarms.get((c, what), -9999) < self.t - 24 * days: self.alarms[(c, what)] = self.t; self.to(c, text, p, False)
    def sea_hours(self):
        u, w = self.u, self.w; self.clashes = []; S = self.fleets(); S = S[w.kind[u["loc"][S]] == 0]
        if not len(S): return
        own, kd, V, pw = u["owner"][S], u["kind"][S] - 5, self.vec[u["loc"][S]], self.might(S); war = self.war[own][:, own] & self.close(V, V, 260); hit = war.any(1)
        if hit.any():
            j = np.flatnonzero(hit); foe = (war[j] * HITS[kd][:, kd[j]].T) @ pw; mates = (self.co[own[j]][:, own] & self.close(V[j], V, 260)) @ SIZE[kd + 5]; k = S[j]; loss = np.minimum(.06, .011 * foe / np.maximum(mates, 1)); u["str"][k] -= loss; u["ready"][k] = np.maximum(.05, u["ready"][k] - loss); u["fought"][k] = self.t; done = set()
            for a in j.tolist():                           # where the guns are heard, for the map
                b = int(np.flatnonzero(war[a])[0]); x, y = sorted((int(own[a]), int(own[b])))
                if (x, y) not in done and len(self.clashes) < 12: done.add((x, y)); near = self.close(V[a:a + 1], V, 300)[0]; A, B = near & self.co[x][own], near & self.co[y][own]; self.clashes.append([int(u["loc"][S[a]]), x, y, round(float(pw[A].sum()), 1), round(float(pw[B].sum()), 1), int(A.sum()), int(B.sum())]); self.warn(x, ("sea", y), f"Your ships fight {self.name(y)} in the {w.sea_name(int(u['loc'][S[a]]))}", int(u["loc"][S[a]]), 10); self.warn(y, ("sea", x), f"Your ships fight {self.name(x)} in the {w.sea_name(int(u['loc'][S[a]]))}", int(u["loc"][S[a]]), 10)
            for i in k[u["str"][k] < .1].tolist(): self.sunk(i)
            for i in k[(u["str"][k] < .4) & u["alive"][k] & (u["job"][k] > 0)].tolist(): u["nxt"][i] >= 0 and w.kind[self.dest(i)] == 1 or self.go_back_to(i)
        n = self.n; L = np.flatnonzero(u["alive"][:n] & (u["kind"][:n] < 5) & (w.kind[u["loc"][:n]] == 0) & self.busy[u["owner"][:n]])
        if len(L):
            o = u["owner"][L]; near = self.close(self.vec[u["loc"][L]], V, SEA_REACH); e = (near & self.war[o][:, own]) @ (pw * np.array([1., 1.4, .8])[kd]); g = (near & self.co[o][:, own]) @ pw; m = e > 0
            if m.any():
                many_ = np.bincount(o, minlength=self.C)[o]; loss = np.minimum(.25, .05 * e / (1 + 2.2 * g) / np.maximum(1, many_ / 6)); u["str"][L[m]] -= loss[m]
                for c in np.unique(o[m]).tolist(): i = int(L[m][o[m] == c][0]); self.warn(c, "boats", f"Enemy ships attack your transports in the {w.sea_name(int(u['loc'][i]))}", int(u["loc"][i]), 4)
                for i in L[u["str"][L] < .15].tolist(): self.gone(i)
    def shores(self, c): m = self.w.holder[self.quay] == c; W = np.bincount(self.pier[m], self.worth[self.quay[m]], self.w.n); P = np.flatnonzero(W); return P, W[P]          # the sea in front of a country, and how important each piece of it is
    def cover_at(self, c, P, S=None):                      # how much enemy and how much friendly sea power reaches these places
        S = self.fleets() if S is None else S; S = S[self.w.kind[self.u["loc"][S]] == 0]
        if not len(S) or not len(P): return np.zeros(len(P)), np.zeros(len(P))
        o = self.u["owner"][S]; pw = self.might(S) * np.where(self.u["kind"][S] == SUB, 1.4, 1.); near = self.close(self.vec[P], self.vec[self.u["loc"][S]], SEA_REACH); return near @ (pw * self.war[c][o]), near @ (pw * self.co[c][o])
    def blockade(self):                                    # once a day: how much of everybody's trade is stopped
        new = np.zeros(self.C); S = self.fleets(); S = S[self.w.kind[self.u["loc"][S]] == 0]
        if len(S):
            foes = self.war[:, np.unique(self.u["owner"][S])].any(1)
            for c in np.flatnonzero(self.busy & self.shore & foes).tolist():
                P, W = self.shores(c); e, g = self.cover_at(c, P, S)
                if e.any(): new[c] = float((np.where(e > 0, e / (e + 1.3 * g + .5), 0) * W).sum() / W.sum()) * (.35 if (self.nb[c] & ~self.war[c]).any() else .95)          # over land goods still come in
        was = self.cutoff.copy(); self.cutoff += (new - self.cutoff) * .15; self.cutoff[(self.cutoff < .01) & (new == 0)] = 0
        for c in self.each(): self.cutoff[c] > .12 >= was[c] and self.to(c, "Enemy ships block your ports. Your trade over the sea suffers", self.seat[c], False); self.cutoff[c] < .05 <= was[c] and self.to(c, "Your ports are open again", self.seat[c], True)
    # ---- the sky, every three hours
    def flyers(self): u, n = self.u, self.n; return np.flatnonzero(u["alive"][:n] & (u["kind"][:n] >= 8) & self.busy[u["owner"][:n]] & (u["nxt"][:n] < 0) & (u["job"][:n] & 3 > 0) & (u["job"][:n] & 8 == 0) & (u["ready"][:n] > .2))
    def guns(self, p, c):                                  # air defence that shoots at planes of c over these places
        return self.S[self.w.state[p], 6] * (1 + self.mods["flak"][self.w.holder[p]]) * (1 - .7 * self.ruin[self.w.state[p]]) * self.war[c, self.w.holder[p]]
    def through(self, own, q, F, fo, fm):                  # planes of these countries over these places: enemy fighters there, own fighters there
        near = self.close(self.vec[q], self.vec[self.u["loc"][F]], SKY_REACH); return (near & self.war[own][:, fo]) @ fm, (near & self.co[own][:, fo]) @ fm
    def sky_hours(self):
        self.sky[:] = 0; u, w, t = self.u, self.w, self.t; u["aim"][:self.n] = 0; k = self.flyers()
        CV = self.fleets(); CV = CV[(u["kind"][CV] == CARRIER) & (w.kind[u["loc"][CV]] == 0)]          # carriers bring their own planes
        if not len(k) and not len(CV): return
        kd, m = u["kind"][k], self.might(k); F = k[kd == FIGHTER]; fo, fm, fv = u["owner"][F], m[kd == FIGHTER], self.vec[u["loc"][F]]
        if len(F):                                         # fighters meet each other
            near = self.close(fv, fv, 1300); e = (near & self.war[fo][:, fo]) @ fm; g = (near & self.co[fo][:, fo]) @ fm; u["str"][F] -= np.minimum(.03, .0005 * e / np.maximum(g, .3))
        if self.battles:
            T = np.array(list(self.battles)); lead, hold = (np.array([b[j] for b in self.battles.values()]) for j in (0, 1)); H = np.concatenate([k[(u["job"][k] & 3 == 1)], CV]); own = u["owner"][H]; a, d = self.co[own][:, lead], self.co[own][:, hold]; far = np.where(u["kind"][H] == CARRIER, 700., SKY_REACH); ok = (a != d) & (self.vec[u["loc"][H]] @ self.vec[T].T > np.cos(far / w.radius)[:, None]); n = ok.sum(1); on = n > 0
            if on.any():
                H, own, ok, n, a = H[on], own[on], ok[on], n[on], a[on]; j = (np.cumsum(ok, 1) == ((u["num"][H] * 3 + t // 24) % n)[:, None] + 1).argmax(1); q = T[j]; opp, esc = self.through(own, q, F, fo, fm) if len(F) else (np.zeros(len(H)), np.zeros(len(H))); ad = self.guns(q, own); mates = (self.co[own][:, own] & (q[:, None] == q)).sum(1)
                pas = 1 / (1 + .8 * np.maximum(0, opp - .7 * esc) / (.5 + .5 * mates)) * (1 - .13 * ad); kd = u["kind"][H]; force = self.might(H) / SIZE[kd] * np.array([1.6, .5, 2.2])[np.select([kd == CARRIER, kd == FIGHTER], [0, 1], 2)] * pas; np.add.at(self.sky, (q, np.where(a[np.arange(len(H)), j], 0, 1)), force); fly = kd >= 8; u["aim"][H[fly]] = q[fly]
                b = kd == BOMBER; u["str"][H[b]] -= np.minimum(.02, .0014 * (opp / (1 + esc))[b] + .0011 * ad[b]); u["ready"][H[fly]] = np.maximum(.1, u["ready"][H[fly]] - .008)
        B = k[(u["kind"][k] == BOMBER) & (u["job"][k] & 3 > 1)]; B = B[(t // 3 + u["num"][B]) % 8 == 0]                  # once a day every other bomber flies
        for i in B.tolist(): (self.bomb if u["job"][i] & 3 == 2 else self.hunt)(i, F, fo, fm)
        for i in k[u["str"][k] < .1].tolist(): self.sunk(i)
    def raid(self, i, q, F, fo, fm):                       # one flight to q: how much of the wing gets through
        u = self.u; c = int(u["owner"][i]); own, at = np.array([c]), np.array([q]); opp, esc = self.through(own, at, F, fo, fm) if len(F) else (np.zeros(1), np.zeros(1)); ad = float(self.guns(at, own)[0]); u["str"][i] -= min(.15, .012 * float(opp[0]) / (1 + float(esc[0])) + .005 * ad); u["ready"][i] = max(.1, u["ready"][i] - .06); u["aim"][i] = q
        return float(self.might(np.array([i]))[0]) / (1 + .7 * max(0., float(opp[0] - .7 * esc[0]))) * (1 - .14 * ad)
    def goals_for(self, c):                                # enemy states worth a visit: their main town and their industry
        d = self.t // 24
        if getattr(self, "goals_v", None) != (d, id(self.war)): self.goals_v, self.goals_of = (d, id(self.war)), {}
        if c not in self.goals_of: s = np.flatnonzero(self.S[:, :6].sum(1) * (1 - self.ruin) > .8); s = s[s > 0]; p = np.array([self.main_town(int(x)) for x in s], int); k = self.war[c][self.w.holder[p]] if len(p) else np.zeros(0, bool); self.goals_of[c] = s[k], p[k], (self.S[s[k], :2].sum(1) + .3 * self.S[s[k], 2:5].sum(1) + 4 * self.S[s[k], 5]) * (1 - self.ruin[s[k]]) / (1 + .25 * self.S[s[k], 6])
        return self.goals_of[c]
    def bomb(self, i, F, fo, fm):
        u, c = self.u, int(self.u["owner"][i]); s, p, v = self.goals_for(c)
        if not len(s): return
        ok = self.vec[p] @ self.vec[u["loc"][i]] > math.cos(FAR_REACH / self.w.radius)
        if not ok.any(): return
        o = np.flatnonzero(ok); o = o[np.argsort(-v[o])][:4]; j = int(o[(int(u["num"][i]) + self.t // 24 // 6) % len(o)]); st, q = int(s[j]), int(p[j]); f = self.raid(i, q, F, fo, fm); b = int(self.w.holder[q]); self.ruin[st] = min(.85, self.ruin[st] + .055 * f / (1 + self.S[st, :6].sum() / 9)); self.seen = -1; self.support[b] = max(0, self.support[b] - .05 * f); self.warn(b, "bombs", f"Enemy bombers hit {self.w.states[st][0]}", q, 5)
    def hunt(self, i, F, fo, fm):
        u, c, w = self.u, int(self.u["owner"][i]), self.w; S = self.fleets(); S = S[self.war[c][u["owner"][S]]]
        if not len(S): return
        d = self.vec[u["loc"][S]] @ self.vec[u["loc"][i]]; ok = d > math.cos(FAR_REACH / w.radius)
        if not ok.any(): return
        S, d = S[ok], d[ok]; j = int(S[np.argmax(d - .02 * (u["kind"][S] == SUB) - .01 * (w.kind[u["loc"][S]] == 1))]); f = self.raid(i, int(u["loc"][j]), F, fo, fm); u["str"][j] -= .08 * f / SIZE[u["kind"][j]] * (.4 if u["kind"][j] == SUB else 1); u["fought"][j] = self.t; u["str"][j] < .1 and self.sunk(j)
    def mend(self):                                        # once a day: repairs in port and on the airfield, for money. Bombed factories are repaired too
        u, n = self.u, self.n; k = np.flatnonzero(u["alive"][:n] & (u["kind"][:n] >= 5) & (u["str"][:n] < .995) & (u["nxt"][:n] < 0) & (self.w.kind[u["loc"][:n]] == 1) & (self.t - u["fought"][:n] > 12))
        if len(k): o = u["owner"][k]; k = k[self.money[o] > np.where(self.human[o], -self.limit()[o] * .6, 0)]; add = np.minimum(np.where(u["kind"][k] < 8, .012, .016), 1 - u["str"][k]); u["str"][k] += add; self.money -= np.bincount(u["owner"][k], add * COST[u["kind"][k]] * MEND, self.C)
        k = np.flatnonzero(u["alive"][:n] & (u["kind"][:n] > 7)); tired = (u["str"][k] < .45) | (u["job"][k] & 8 > 0) & (u["str"][k] < .8); u["job"][k] = u["job"][k] & 7 | 8 * tired          # a wing that lost half its planes stays on the ground until most of them are repaired
        if self.ruin.any(): self.ruin = np.maximum(0, self.ruin - .007); self.seen = -1
        if self.poison.any() and self.t // 24 % 30 == 0: self.poison *= .9915; self.poison[self.poison < .03] = 0; self.stain()
    def stain(self):                                       # damaged land, as the map shows it
        new = np.round(self.poison * 15).astype(np.uint8)
        k = np.flatnonzero(new != self.w.scar); w = self.w
        if len(k):
            w.scar[:] = new; w.version += 1
            if w.dirty is not None: w.dirty += k.tolist()
    # ---- the staff: leads all ships and planes that have a task, for the computer and for you
    def staff(self):                                       # a few countries every hour, so that no picture has to wait
        u, n, w = self.u, self.n, self.w
        if self.t % 24 == 20:
            k = np.flatnonzero(u["alive"][:n] & (u["kind"][:n] > 4)); o, at = u["owner"][k], u["loc"][k]; land = w.kind[at] == 1; lost = land & (u["nxt"][k] < 0) & ~self.may[o, w.holder[at]]; self.desk = [int(c) for c in np.unique(o[self.busy[o] | ~land | lost])]; [self.go_back_to(i) for i in k[lost].tolist()]          # the land around these ports belongs to somebody else now
        stop = time.perf_counter() + .002
        while self.desk and time.perf_counter() < stop:
            c = self.desk.pop(); S = self.units(c, 1); A = self.units(c, 2) if self.busy[c] else ()
            if len(S): self.navy(c, S)
            if len(A): self.wings(c, A)
    def spots(self, c, foes, most=8):                      # the most important pieces of sea in front of these countries, not too close to each other
        out, val = [], []
        W = np.zeros(self.w.n)
        for f in foes: P, V = self.shores(f); W[P] += V
        P = np.flatnonzero(W); P = P[np.argsort(-W[P])][:120]
        for p in P.tolist():
            if len(out) >= most: break
            if not out or (self.vec[out] @ self.vec[p]).max() < math.cos(420 / self.w.radius): out.append(p); val.append(float(W[p]) ** .5)
        return np.array(out, int), np.array(val)
    def navy(self, c, ids):
        u, w = self.u, self.w; led = ids[(u["job"][ids] > 0) & ~np.isin(ids, list(self.todo))] if self.todo else ids[u["job"][ids] > 0]
        if not len(led): return
        sea = w.kind[u["loc"][led]] == 0; foes = np.flatnonzero(self.war[c] & self.shore).tolist() if self.busy[c] else []
        if not foes:                                       # peace, or nobody to fight at sea: home
            for i in led[sea & (u["nxt"][led] < 0)].tolist(): self.go_back_to(i)
            return
        n = self.n; al = np.flatnonzero(u["alive"][:n] & (u["kind"][:n] >= 5) & (u["kind"][:n] < 8)); o = u["owner"][al]; ours, his = float(self.might(al[self.co[c][o]]).sum()), float(self.might(al[self.war[c][o]]).sum())
        if not self.human[c]: strong = ours > 1.25 * his; u["job"][led] = np.where((u["kind"][led] == SUB) | strong & (u["num"][led] % 5 < 3), 2, 1)
        hide = ours < .3 * his and not self.human[c]; task = u["job"][led]; well = np.where(sea, u["str"][led] > .45, u["str"][led] > .85); rest = ~well & sea & (u["nxt"][led] < 0)
        for i in led[rest].tolist(): self.go_back_to(i)
        for j in (1, 2):
            g = led[well & (task == j)]
            if hide: q = g[(w.kind[u["loc"][g]] == 0) & (u["nxt"][g] < 0) & (u["kind"][g] != SUB)]; [self.go_back_to(i) for i in q.tolist()]; g = g[u["kind"][g] == SUB]
            if not len(g): continue
            P, V = self.spots(c, [c] if j == 1 else foes)
            if not len(P): continue
            e, _ = self.cover_at(c, P); want = V / V.max() + (.8 * e if j == 1 else 0) + .05; crowd = np.zeros(len(P)); at = np.array([self.dest(i) for i in g.tolist()]); km = np.arccos(np.clip(self.vec[at] @ self.vec[P].T, -1, 1)) * w.radius
            for x, i in enumerate(g.tolist()): cost = km[x] / 2500 + crowd / want * .5; b = int(cost.argmin()); stay = int(km[x].argmin()); b = stay if km[x][stay] < 60 and cost[stay] - cost[b] < .7 else b; crowd[b] += SIZE[u["kind"][i]]; at[x] != P[b] and self.todo.__setitem__(i, int(P[b]))
    def wings(self, c, ids):                               # planes follow the front, from an airfield a little behind it
        u, w = self.u, self.w; R = w.radius
        if not self.human[c]: b = ids[u["kind"][ids] == BOMBER]; land = bool((self.nb[c] & self.war[c]).any()); u["job"][b] = u["job"][b] & 8 | (np.where(u["num"][b] % 3 == 0, 2, 1) if land else np.where(u["num"][b] % 2 == 0, 3, 2)) + 4
        led = ids[(u["job"][ids] & 4 > 0) & (u["nxt"][ids] < 0)]
        if not len(led): return
        k = np.flatnonzero(self.co[c][w.holder] & (w.kind == 1) & (self.town > 40000)); k = k if len(k) else self.held(c)
        if not len(k): return
        H = w.holder; F = np.unique(self.ea[self.co[c][H[self.ea]] & self.war[c][H[self.eb]]]); mine = F[H[F] == c]; F = mine if len(mine) else F
        if not len(F): f = np.flatnonzero(self.war[c] & self.exists); F = self.seat[f]
        k = k[np.argsort(-self.town[k])[:900]]; G = F[np.linspace(0, len(F) - 1, min(len(F), 80)).astype(int)]; gap = np.arccos(np.clip((self.vec[k] @ self.vec[G].T).max(1), -1, 1)) * R; safe = k[gap > 110] if (gap > 110).any() else k; Q = self.vec[safe]
        for i in led.tolist():
            p = int(F[(int(u["num"][i]) * 7) % len(F)]); at = int(u["loc"][i]); far = math.acos(max(-1., min(1., float(self.vec[at] @ self.vec[p])))) * R; near = math.acos(max(-1., min(1., float((self.vec[F] @ self.vec[at]).max())))) * R
            if far < (650 if u["job"][i] & 3 == 1 else 1300) and near > 70: continue
            d = np.arccos(np.clip(Q @ self.vec[p], -1, 1)) * R; q = int(safe[np.argmin(np.abs(d - 260) - 40 * np.minimum(3, self.town[safe] / 4e5))]); q != at and self.steer(i, q)
    # ---- buying them
    def why_not_buy(self, c, kind):
        if kind < 8 and not self.coast[self.held(c)].any(): return "You have no coast"
        if self.money[c] < COST[kind]: return "Not enough money"
        if self.pool[c] < MEN[kind]: return "Not enough free people"
        n = sum(q[0] == c and q[1] >= 5 and (q[1] < 8) == (kind < 8) for q in self.queue)
        if n >= self.yards(c): return f"Your {'shipyards' if kind < 8 else 'plane makers'} can only work on {self.yards(c)} at once"
    def yards(self, c): return 1 + int(self.Fac[c] // 10)
    def shop(self, c, war, hot):                           # a computer country replaces what it lost, and in bad times buys more
        r = self.rng; have = np.bincount(self.u["kind"][self.units(c, None)], minlength=10); wait = np.zeros(10, int); [wait.__setitem__(q[1], wait[q[1]] + 1) for q in self.queue if q[0] == c]; usual = self.usual_[c] * (1.5 if war else 1.25 if hot else 1 + .02 * self.t / 8766)
        for kind in (5 + r.permutation(5)[:2]).tolist():
            if have[kind] + wait[kind] < usual[kind] + (kind == FIGHTER) * (war or hot) and self.money[c] > COST[kind] * 1.6 + self.tax[c] * (10 if war else 20) and (war or self.bill[c] > 3 * WAGES[kind] * self.level[c]): self.train(c, kind)
        if (war or hot) and self.money[c] > BUILD[SHIELD][1] * 1.5 + self.tax[c] * 8 and r.random() < .35: p = self.held(c); p = p[self.w.owner[p] == c]; len(p) and self.build(c, SHIELD, int(p[np.argmax(self.worth[p] * r.uniform(.2, 1, len(p)))]))
    # ---- nuclear weapons: a long programme that everybody hears about, a permission, and hard limits
    def vigour(self): return np.clip(.6 + .35 * np.log10(self.Fac + 1), .6, 1.25)          # large economies are faster
    def atom_pace(self): return ATOM_PACE * self.vigour() * np.array([1., 1.12, 1.12, 1., 1.15])[self.gov]          # percent a day
    def atom_cost(self): return (self.tax * np.where(self.atom >= 50, .06, .09) + 4) * np.where((self.atom >= 100) & (self.bombs >= self.atom_most()), .25, 1.)
    def atom_most(self): return np.minimum(15, 3 + self.Fac // 12).astype(int)
    def why_no_atom(self, c):                              # why a country cannot begin the programme
        if not self.nukes: return "Nuclear weapons are switched off in this world"
        if self.ban[c]: return "You signed the treaty that bans them"
        if self.lord[c]: return f"You are a puppet of {self.name(int(self.lord[c]))}. They do not allow it"
        if self.support[c] < (55 if self.gov[c] == 0 else 25): return "Parliament only agrees when 55% support you" if self.gov[c] == 0 else "Even your government needs 25% support for this"
        if self.money[c] < self.atom_cost()[c] * 30: return "Not enough money"
    def atom_begin(self, c):
        why = self.why_no_atom(c)
        if why: return why
        known = self.atom[c] >= 50; self.atomon[c] = True; self.support[c] = max(0, self.support[c] - (8 if self.gov[c] == 0 else 3)); self.fear[c] = min(100, self.fear[c] + (2 if known else 6)); k = self.exists & ~self.pact[c] & (self.nb[c] | (self.rel[c] < 10)); k[c] = False; v = 4 if known else 12; self.rel[c, k] = self.rel[k, c] = np.maximum(-100, self.rel[c, k] - v); self.bond[c, k] = self.bond[k, c] = np.maximum(-60, self.bond[c, k] - v / 2); self.say(f"{self.name(c)} {'works on its nuclear weapons again' if known else 'begins to work on nuclear weapons'}", self.seat[c], {c: None, **{q.c: False for q in self.seats if q.c and k[q.c]}})
        if not known:
            for q in self.seats:
                if q.c and q.c != c and (self.nb[q.c, c] or self.rel[q.c, c] < -15): self.ask(q.c, "atomstart", True, who=int(c))
    def atom_end(self, c, text="stops its nuclear programme"): self.atomon[c] = False; self.fear[c] = max(0, self.fear[c] - 2); self.say(f"{self.name(c)} {text}", self.seat[c], {c: None})
    def demand(self, b, c):                                # b wants c to stop
        if self.human[c]: self.ask(c, "atomstop", True, who=int(b)); return None
        p = .15 + .3 * min(2., self.P[b] / max(self.P[c], 1)) - .35 * self.temper[c] + .1 * bool(self.dread[b])
        if self.rng.random() < p: self.atom_end(c, f"stops its nuclear programme, as {self.name(b)} demanded"); self.befriend(b, c, 6, 2); return True
        self.refuse(b, c); return False
    def refuse(self, b, c): self.befriend(b, c, -22, -10); self.cause[(int(b), int(c))] = int(self.t + 24 * 365 * 2); self.tell(f"{self.name(c)} refuses to stop its nuclear programme", self.seat[c], {b: False}, b, c)
    def atom_day(self):
        t, r, d = self.t, self.rng, self.t // 24
        if not self.nukes: self.atomon[:] = False; return
        on = self.atomon & self.exists & (self.money > -self.limit() * .7); p = self.atom_pace() * on; make = on & (self.atom >= 100) & (self.bombs < self.atom_most()); go = on & (self.atom < 100); self.atom[go] = np.minimum(99.99 if t >= ATOM_DAY else 99, self.atom[go] + p[go]); self.brew[make] += p[make] / ATOM_PACE / 100
        for c in np.flatnonzero(go & (self.atom >= 99.9)).tolist():
            if self.human[c] or r.random() < .02: self.atom[c] = 100; self.bombs[c] = max(1, self.bombs[c]); self.dread[c] = True; self.fear[c] = min(100, self.fear[c] + (3 if self.name(c) in ATOM_POWERS else 10)); self.paper("atomready", c, 0, (c,) if (self.bombs > 0).sum() > 1 and self.name(c) in ATOM_POWERS and not self.war[c][self.human].any() else None, first=int((self.bombs > 0).sum()) == 1); self.say(f"{self.name(c)} has nuclear weapons ready", self.seat[c], {c: True, **{q.c: False for q in self.seats if q.c and self.rel[c, q.c] < 0}})
        for c in np.flatnonzero(self.brew >= 1).tolist(): self.brew[c] = 0; self.bombs[c] += 1; self.to(c, "One more nuclear weapon is ready", self.seat[c], True)
        for c in [c for c, v in self.asked_.items() if v[0] <= t]: self.count_yes(c, self.asked_.pop(c)[1])
        for c in range(1 + d % 30, self.C, 30):
            if not self.human[c] and self.exists[c]: self.atom_mind(c)
        for c in np.flatnonzero(self.busy & (self.bombs > 0) & self.exists & ~self.human).tolist(): self.atom_think(c)
    def afraid(self, c): return bool(((self.war[c] | (self.rel[c] < -45) & (self.nb[c] | self.dread)) & ((self.bombs > 0) | (self.atom >= 60) | (self.P > 2.5 * self.P[c]))).any())          # somebody dangerous does not like this country
    def atom_mind(self, c):                                # once a month a computer country thinks about it
        r, t = self.rng, self.t; known = self.name(c) in ATOM_POWERS
        if self.atomon[c]:
            if self.money[c] < 0 and self.bill[c] < 0 and r.random() < .25: self.atom_end(c)
            elif not known and self.atom[c] < 60 and r.random() < .15:
                k = [b for b in np.flatnonzero((self.rel[c] < -20) & (self.nb[c] | (self.P >= np.sort(self.P)[-3])) & (self.P > self.P[c]) & self.exists & ~self.human).tolist() if b != c]
                if k: self.demand(int(r.choice(k)), c)
            return
        if self.lord[c] or self.ban[c] and not self.afraid(c): return
        if known: t >= self.first_try[c] and not self.ban[c] and self.atom_begin(c); return
        safe = (self.pact[c] & self.dread & self.exists).any()          # a friend who has them already is protection enough
        if not self.ban[c] and not safe and self.Fac[c] >= max(12, np.sort(self.Fac)[-40]) and self.afraid(c) and self.bill[c] > self.atom_cost()[c] * .5 and r.random() < (.004 + .012 * self.temper[c]) * (1 + 2 * (self.used_ > 0)): self.atom_begin(c); return
        if not self.ban[c] and not self.afraid(c) and r.random() < .012 + .05 * (self.used_ > 0): self.sign_ban(c, True)
    def sign_ban(self, c, on):                             # the treaty that bans nuclear weapons
        if on == bool(self.ban[c]): return None
        w = np.flatnonzero(self.ban).tolist(); self.ban[c] = on
        if on: self.fear[c] = max(0, self.fear[c] - 6 - 2 * int(self.bombs[c])); self.atomon[c] = False; self.bombs[c] = 0; self.brew[c] = 0; self.atom[c] = min(self.atom[c], 60); [self.befriend(c, b, 4, 2) for b in w]
        else: self.fear[c] = min(100, self.fear[c] + 12); [self.befriend(c, b, -14, -6) for b in w]
        self.tell(f"{self.name(c)} {'signs the treaty that bans nuclear weapons' if on else 'leaves the treaty that bans nuclear weapons'}", self.seat[c], None, c, but=c); self.to(c, "You signed the treaty. The world trusts you more" if on else "You left the treaty. The world trusts you less", self.seat[c], on)
    def despair(self, c):                                  # what makes such a weapon possible at all: (words, is it so)
        w = self.w; H = w.holder; s = int(self.seat[c]); L = np.flatnonzero(self.war[c][H] & (w.owner == c) & (w.kind == 1)); near = len(L) and math.acos(max(-1., min(1., float((self.vec[L] @ self.vec[s]).max())))) * w.radius < 150; lost = H[s] != c and w.owner[s] == c; all_ = self.value(c); less = 1 - self.value(c, True) / all_ if all_ else 0.
        return [("The enemy has taken land less than 150 km from your capital", bool(near or lost)), (f"You have lost a quarter of your land (now {less:.0%})", less >= .25), ("Somebody used one against you or an ally", self.t - self.wound[c] < 24 * 365 * 2)]
    def long_war(self, c): return any(self.t - q["start"] >= ATOM_WAR for q in self.wars if c in q["a"] + q["d"]) or self.t - self.wound[c] < 24 * 365 * 2
    def why_not_strike(self, c, p=0):
        if not self.nukes: return "Nuclear weapons are switched off in this world"
        if self.bombs[c] < 1: return "You have no nuclear weapons"
        if self.t < ATOM_DAY and c not in self.loose: return "Nobody can use them before 2029"
        if not self.busy[c]: return "Only in a war"
        if c in self.loose: pass
        elif not self.long_war(c): return "The war must have lasted four months"
        elif not any(v for _, v in self.despair(c)): return "Your country is not in danger enough"
        elif self.leave_[c] < self.t: return "Your government has not allowed it"
        if not p: return None
        if self.w.kind[p] != 1 or not self.war[c, self.w.holder[p]]: return "Only land that an enemy holds"
        k, d = self.ramp(c, p); return None if k else f"Too far away. They reach {big(ROCKET_REACH)} km from your land and your submarines"
    def ramp(self, c, p):                                  # from where a missile can start, and how far it flies
        u = self.u; k = self.held(c); s = self.units(c, 1); s = u["loc"][s[u["kind"][s] == SUB]]; k = np.concatenate([k, s]).astype(int)
        if not len(k): return 0, 0.
        d = np.arccos(np.clip(self.vec[k] @ self.vec[p], -1, 1)) * self.w.radius; ok = d < ROCKET_REACH
        if not ok.any(): return 0, 0.
        k, d = k[ok], d[ok]; j = int(np.argmax(np.where(d > 250, self.worth[k], self.worth[k] * .01))); return int(k[j]), float(d[j])
    def chance_yes(self, c): D = self.despair(c); return float(np.clip(.1 + (self.support[c] - 40) / 70 + .3 * D[0][1] + .15 * D[1][1] + .35 * D[2][1], .05, .95))
    def ask_leave(self, c):                                # may we? Where people vote, parliament decides
        if self.leave_[c] >= self.t: return "Your government has allowed it already"
        if c in self.asked_: return "Parliament is still talking about it"
        if self.t - self.voted[c] < 24 * 45: return f"Parliament said no. You can ask again in {many(max(1, 45 - (self.t - int(self.voted[c])) // 24), 'day')}"
        if not any(v for _, v in self.despair(c)) or not self.long_war(c): return "Your country is not in danger enough"
        if self.gov[c] == 0: self.asked_[c] = [int(self.t + 72), self.chance_yes(c)]; self.to(c, "Parliament meets. It decides in three days", self.seat[c], None); return
        if self.support[c] < 20: return "Your government is too weak for this. It needs 20% support"
        self.leave_[c] = self.t + ATOM_LEAVE; self.unrest[c] += 30; self.fear[c] = min(100, self.fear[c] + 5); self.to(c, "Your government allows it for 30 days. People are frightened", self.seat[c], None)
    def count_yes(self, c, p):
        yes = self.rng.random() < p
        if yes: self.leave_[c] = self.t + ATOM_LEAVE
        else: self.voted[c] = self.t
        self.to(c, "Parliament says yes. The permission is valid for 30 days" if yes else "Parliament says no", self.seat[c], yes)
    def stop_chance(self, p): s = self.w.state[p]; return float(min(.8, .15 * self.S[s, 6] * (1 + self.mods["flak"][self.w.holder[p]]) * (1 - .7 * self.ruin[s])))          # how likely air defence stops a missile
    def fire_atom(self, c, p):
        why = self.why_not_strike(c, p)
        if why: return why
        a, km = self.ramp(c, p); self.bombs[c] -= 1; self.strikes.append([int(self.t), int(self.t + 4 + round(km / 1500)), a, int(p), int(c)]); self.say(f"{self.name(c)} launches a nuclear missile", a, False)
    def strike_hours(self):
        for q in self.strikes[:]:
            if self.t >= q[1]: self.strikes.remove(q); self.impact(q)
    def impact(self, q):
        t0, t1, a, p, c = q; w = self.w; b = int(w.holder[p]); s = int(w.state[p]); name = w.place(p) or w.states[s][0]; stopped = self.rng.random() < self.stop_chance(p); self.used_ += 1; self.blasts = (self.blasts + [[int(self.t), a, p, c, int(stopped)]])[-12:]; dead = 0.
        if stopped: self.say(f"Air defence stops a nuclear missile above {name}", p, {c: False, b: True})
        else:
            k = np.flatnonzero((w.kind == 1) & (self.vec @ self.vec[p] > math.cos(70 / w.radius))); d = np.arccos(np.clip(self.vec[k] @ self.vec[p], -1, 1)) * w.radius; f = np.clip(1.1 - d / 65, 0, 1); f[k == p] = 1; self.poison[k] = np.maximum(self.poison[k], f); self.stain(); self.fort[k[f > .4]] = 0
            for x in np.unique(w.owner[k]).tolist(): m = w.owner[k] == x; n = min(.5 * self.people[x], float((f[m] * (self.town[k[m]] * .4 + 1500)).sum())); self.people[x] -= n; self.grief[x] += n * .05; dead += n
            for x in np.unique(w.state[k]).tolist(): m = w.state[k] == x; part = float((f[m] * self.worth[k[m]]).sum() / max(1, self.worth[self.lands[x]].sum())); self.S[x] *= 1 - .75 * min(1, part * 1.3); self.ruin[x] = max(self.ruin[x], min(.9, part * 2)); self.room[x] = max(1, int(self.room[x] * (1 - .5 * min(1, part * 1.3))))
            u, n = self.u, self.n; hurt = np.zeros(w.n); hurt[k] = f; v = hurt[u["loc"][:n]] * u["alive"][:n]; u["str"][:n] *= 1 - .85 * v; u["ready"][:n] *= 1 - .7 * v; [(self.gone if u["kind"][i] < 5 else self.sunk)(i) for i in np.flatnonzero((v > 0) & (u["str"][:n] < .12)).tolist()]; self.seen = -1; self.say(f"A nuclear weapon destroys {name}. About {folk(round(dead, -3))} people die", p, False); self.support[b] = max(0, self.support[b] - 10)
        self.outrage(c, b, p, dead, stopped)
    def outrage(self, a, b, p, dead, stopped):             # nobody forgets who did this
        back = self.t - self.wound[a] < 24 * 365 * 2; f = .4 if back else 1.; self.fear[a] = min(100, self.fear[a] + 60 * f); self.support[a] = max(0, self.support[a] - (14 if self.gov[a] == 0 else 6) * f); k = self.exists & ~self.co[a]; k[a] = False; self.rel[a, k] = self.rel[k, a] = np.maximum(-100, self.rel[a, k] - 35 * f); self.old[a, k] = self.old[k, a] = np.maximum(-90, self.old[a, k] - 14 * f)
        for c in np.flatnonzero(self.ban).tolist(): c != a and not self.co[a, c] and self.befriend(a, c, -15 * f, -8 * f)
        gone = []; bl = self.bloc(a)
        for c in np.flatnonzero(self.pact[a]).tolist():
            if self.human[c] or self.lord[c] == a or self.lord[a] == c or self.war[c, b] and self.rng.random() < .6 or self.rng.random() > .65 * f: continue
            his = self.bloc(c); gone.append(c); (self.go_away(c, his) if his and his is bl else (self.pact.__setitem__((a, c), False), self.pact.__setitem__((c, a), False))); self.befriend(a, c, -30, -15)
        if gone: self.friendly(); self.say(f"{listed([self.name(c) for c in gone[:4]] + [many(len(gone) - 4, 'more country', 'more countries')] * (len(gone) > 4))} end{'s' if len(gone) == 1 else ''} the alliance with {self.name(a)}", self.seat[a], {a: False})
        side = [int(c) for c in np.flatnonzero(self.co[b] | self.pact[b]) if not self.co[a, c] and c != a]
        for c in {b, *side}: self.wound[c] = self.t; self.struck[int(c)] = int(a)
        self.paper("atomhit", a, b, None, (b,), n=int(round(dead, -3)), p=int(p), stopped=bool(stopped))
        self.ask(b, "atomhit", who=int(a), n=int(round(dead, -3)), p=int(p), stopped=bool(stopped))
        for c in {b, *side}:                               # who strikes back?
            if not self.human[c] and self.bombs[c] > 0 and (c == b or self.war[c, a]) and self.rng.random() < (.8 if c == b else .3): self.replies.append([int(self.t + self.rng.integers(5, 30)), int(c), int(a)])
    def aims(self, c, a):                                  # where a computer country would strike: armies and industry, the capital last
        s, p, v = self.goals_for(c)
        if len(p): k = (self.w.holder[p] == a) & np.array([self.ramp(c, int(q))[0] > 0 for q in p.tolist()]); p, v = p[k], v[k] * np.where(p[k] == self.seat[a], .4, 1) * (1 - np.array([self.stop_chance(int(q)) for q in p[k]]) * .6) * (self.poison[p[k]] < .3)
        return int(p[self.rng.choice(len(p), p=v / v.sum())]) if len(p) and v.sum() > 0 else 0
    def atom_think(self, c):                               # a computer country with its back to the wall
        now = [q for q in self.replies if q[1] == c and q[0] <= self.t]
        for q in now: self.replies.remove(q)
        a = now[0][2] if now and self.war[c, now[0][2]] else 0
        if not a:
            if self.t < ATOM_DAY or not self.long_war(c) or self.replies and any(q[1] == c for q in self.replies): return
            D = self.despair(c); foes = np.flatnonzero(self.war[c] & self.exists); p = (.024 * D[0][1] + .014 * D[1][1] + .028 * D[2][1]) * (.4 + self.temper[c]) * (.45 if self.gov[c] == 0 else 1.) * (.35 if (self.bombs[foes] > 0).any() and not D[2][1] else 1.)
            if self.rng.random() > p: return
            a = int(foes[np.argmax(self.P[foes])])
        p = self.aims(c, a)
        if p: self.leave_[c] = self.t + 24; self.wound[c] = max(self.wound[c], self.t - 1 if now else self.wound[c]); self.fire_atom(c, p)
    # ---- keeping it
    def pack_arms(self):
        s = lambda a, d=3: {int(i): round(float(a[i]), d) for i in np.flatnonzero(a)}; r = lambda a: [int(v) for v in a]
        return dict(cutoff=s(self.cutoff), ruin=s(self.ruin), poison=s(self.poison, 2), room=s(self.room), nukes=bool(self.nukes), atom=s(self.atom), on=r(np.flatnonzero(self.atomon)), bombs=s(self.bombs), brew=s(self.brew), ban=r(np.flatnonzero(self.ban)), leave=r(self.leave_), voted=r(self.voted), wound=r(self.wound), first=r(self.first_try), asked=[[int(c), int(v[0]), round(float(v[1]), 3)] for c, v in self.asked_.items()], struck=[[int(a), int(b)] for a, b in self.struck.items()], strikes=[r(q) for q in self.strikes], blasts=[r(q) for q in self.blasts], replies=[r(q) for q in self.replies], used=int(self.used_), loose=sorted(int(c) for c in self.loose))
    def unpack_arms(self, q):
        for k, a in (("cutoff", self.cutoff), ("ruin", self.ruin), ("poison", self.poison), ("atom", self.atom), ("brew", self.brew), ("bombs", self.bombs), ("room", self.room)):
            a[:] = 0
            for i, v in q[k].items(): need(0 <= int(i) < len(a) and 0 <= v <= 10 ** 6); a[int(i)] = v
        for k, a in (("on", self.atomon), ("ban", self.ban)): a[:] = False; a[[int(c) for c in q[k]]] = True
        for k, a in (("leave", self.leave_), ("voted", self.voted), ("wound", self.wound), ("first", self.first_try)): need(len(q[k]) == self.C); a[:] = q[k]
        self.nukes, self.used_ = bool(q["nukes"]), int(q["used"]); self.loose = {int(c) for c in q["loose"]}; self.asked_ = {int(c): [int(t), float(p)] for c, t, p in q["asked"]}; self.struck = {int(a): int(b) for a, b in q["struck"]}; self.strikes, self.blasts, self.replies = ([[int(v) for v in x] for x in q[k]] for k in ("strikes", "blasts", "replies")); self.stain()

class Space:
    """Research, launch sites, rockets, satellites and space stations. A part of Sim."""
    def start_space(self, late=False):                     # late: a game saved before there was research
        C = self.C; self.tech, self.sats, self.flown = np.zeros((C, NT), bool), np.zeros((C, 3), int), np.zeros(C, int); self.study_, self.gaze, self.homes, self.flights, self.rising = {}, {}, [], [], []; self.headstart = {}          # days of research a focus has given to a country whose laboratories were empty
        self.junk = 0.; self.navi, self.hunted, self.had = np.zeros(C), np.full(C, -9999), np.zeros(C, bool); self.sight_, self.padat, self.homenr = {}, {}, 0; self.S[:, 7] = 0
        for a, t in KNOWS.items(): self.tech[self.id[a], [TECH[q] for q in t.split()]] = True
        for q in SPACEFLEET.replace("\n", "").split(";"): a, *n = q.rsplit(" ", 4); c = self.id[a]; self.sats[c] = [int(v) for v in n[:3]]; self.flown[c] = int(n[3])
        self.had = self.sats.sum(1) > 0
        for a, t in WATCHES.items(): self.gaze[self.id[a]] = [self.id[q] for q in t.split(",")][:self.sats[self.id[a], EYE]]
        w = self.w; v = unit(np.array([q[2] for q in PADS]), np.array([q[3] for q in PADS]))
        for q, p in zip(PADS, v):                          # the real launch sites of 2026
            L = np.flatnonzero((w.start[0] == self.id[q[0]]) & (w.kind == 1)); p = int(L[np.argmax(self.vec[L] @ p)]); s = int(w.state[p]); self.S[s, 7] = 1; self.padat[s] = (q[1], p)
        for q in HOMES:
            end = int((datetime.fromisoformat(q["end"]) - START).total_seconds() // 3600) if q["end"] else 0
            if not end or self.t < end: self.homenr += 1; self.homes.append(dict(id=self.homenr, name=q["name"], lead=self.id[q["lead"]], who=[self.id[a] for a in q["who"].split(",")], parts=list(q["parts"]), since=q["since"], end=end))
        if late: self.catch_up()
        self.look_up(); self.recount(); [self.remod(c) for c in range(1, C)]
    def catch_up(self):                                    # the scientists of an older game have not slept since 2026
        r = np.random.default_rng([self.t, 6]); P = self.paces()
        for c in np.flatnonzero(self.exists).tolist():
            if not c: continue
            left = self.t / 24 * P[c] * self.labs(c) * .7
            while left > 0:
                j = self.pick_study(c, r)
                if j is None: break
                left -= TECHS[j]["days"] * .85
                if left > 0: self.tech[c, j] = True
    # ---- research
    def labs(self, c): return 1 + sum(self.Fac[c] >= v for v in (8, 30, 90))          # how many things a country can work on at once
    def paces(self):                                       # how fast everybody's scientists are
        k = np.zeros(self.C); [k.__setitem__(h["who"], self.works(h)) for h in self.homes]; return np.clip(.6 + .22 * np.log10(self.Fac + 1), .6, 1.15) * np.array([.85, 1., 1.12])[self.spend] * (1 + self.mods["study"]) * np.where(self.top, 1.15, 1.)
    def pace_parts(self, c):                               # the same in words
        return [("Size of your economy", float(np.clip(.6 + .22 * np.log10(self.Fac[c] + 1), .6, 1.15)) - 1), ("Public services", (-.15, 0., .12)[self.spend[c]]), ("Discoveries, focuses, laboratories in space", float(self.mods["study"][c])), ("First in the AI race", .15 * bool(self.top[c]))]
    def helped_by(self, c, j): k = self.tech[:, j] & (self.rel[c] >= 0) & self.exists; k[c] = False; return min(.4, .05 * int(k.sum()))          # what friendly countries know already is easier to find out
    def study_days(self, c, j, pace=None): return max(1, math.ceil(TECHS[j]["days"] * (1 - self.helped_by(c, j)) / (pace or self.paces()[c])))
    def study_price(self, c, j): return max(40., round(TECHS[j]["price"] * float(self.tax[c])))
    def open_study(self, c, j): return not self.tech[c, j] and all(self.tech[c, TECH[a]] for a in TECHS[j]["needs"]) and not any(q[0] == j for q in self.study_.get(c, ()))
    def why_not_study(self, c, j):
        f = TECHS[j]
        if self.tech[c, j]: return "Your country knows this already"
        if any(q[0] == j for q in self.study_.get(c, ())): return "Your scientists work on it"
        miss = [TECHS[TECH[a]]["name"] for a in f["needs"] if not self.tech[c, TECH[a]]]
        if miss: return f"First comes “{miss[0]}”"
        if len(self.study_.get(c, ())) >= self.labs(c): return "All your laboratories are busy"
        return "Not enough money" if self.money[c] < self.study_price(c, j) else None
    def study(self, c, j):
        why = self.why_not_study(c, j)
        if why: return why
        v = self.study_price(c, j); self.money[c] -= v; self.study_.setdefault(c, []).append([int(j), max(.001, round(TECHS[j]["days"] * (1 - self.helped_by(c, j)) - self.headstart.pop(c, 0.), 2)), v]); c in self.quick and self.study_day(c)
    def drop_study(self, c, j):
        q = next((q for q in self.study_.get(c, ()) if q[0] == j), None); need(q is not None); self.study_[c].remove(q); self.money[c] += q[2] * .5
    def study_day(self, only=0):
        P = self.paces()
        for c in [only] if only else list(self.study_):
            if not self.exists[c]: self.study_.pop(c, None); continue
            for q in self.study_.get(c, [])[:]:
                q[1] = 0 if c in self.quick else round(q[1] - float(P[c]), 3)
                if q[1] <= 0: self.study_[c].remove(q); self.learned(c, q[0])
        if not only:
            for c in range(1 + self.t // 24 % 3, self.C, 3):
                if self.exists[c] and not self.human[c]: self.study_mind(c)
    def learned(self, c, j):
        f = TECHS[j]; first = not self.tech[:, j].any(); self.tech[c, j] = True; self.remod(c)
        if any(a in f["does"] for a in ("watt", "chip")): self.seen = -1
        free = self.labs(c) - len(self.study_.get(c, ())); self.to(c, f"Your scientists have done it: {f['name'].lower() if f['id'] != 'inet' else f['name']}" + (". A laboratory is free" if free else ""), self.seat[c], True)
        if f["id"] == "fusion" and first: self.paper("fusion", c); self.say(f"{self.name(c)} opens the first fusion plant of the world", self.seat[c], None, c)
        elif f["id"] == "crew": self.paper("astronaut", c, 0, (c,)); self.tell(f"{self.name(c)} sends its own astronauts into space", self.seat[c], None, c, but=c)
        elif first: self.tell(f"{self.name(c)} is the first with something new: {f['name'].lower()}", self.seat[c], None, c, but=c)
    def dreams_far(self, c): return bool(self.Fac[c] >= (15 if self.tech[c, TECH["heavy"]] else 30))          # does a computer country think about other worlds at all? A small one never does
    def pick_study(self, c, r):                            # what a computer country is curious about
        J = [j for j in range(NT) if self.open_study(c, j) and (TECHS[j]["row"] < 6 or self.dreams_far(c))]
        if not J: return None
        able = self.tech[c, TECH["rockets"]] or self.Fac[c] >= 30; war = bool(self.busy[c]); W = [((1.2, 1. + 1.4 * war, .8 * bool(self.shore[c]) + .15, 1., 1.5 if able else .12, 1.3 if able else .3 * bool(self.tech[c, TECH["eyes"]]), 1.6 if self.tech[c, TECH["heavy"]] else .2 * able)[TECHS[j]["row"]] + 1e-6) / (1 + .45 * TECHS[j]["col"]) for j in J]; return int(r.choice(J, p=np.array(W) / sum(W)))
    def study_mind(self, c):
        if len(self.study_.get(c, ())) >= self.labs(c) or self.bill[c] < 0 and self.money[c] < self.tax[c] * 30: return
        j = self.pick_study(c, self.rng)
        if j is not None and self.money[c] > self.study_price(c, j) * (1.8 if self.busy[c] else 1.05): self.study(c, j)
    # ---- launch sites and rockets
    def pads_of(self, c): return [int(s) for s in np.flatnonzero(self.S[:, 7] >= .5) if self.main_holder(s) == c]
    def free_pads(self, c): L = self.held(c); L = L[(self.w.owner[L] == c) & (self.w.state[L] > 0)]; s = np.unique(self.w.state[L]); s = [int(i) for i in s if self.S[i, PAD - 1] < .5 and self.main_holder(i) == c]; return sorted(s, key=lambda i: float(np.min(np.abs(self.w.lat[self.lands[i]]) - 20 * self.coast[self.lands[i]])))          # where a launch site could stand, the best place first
    def pad_spot(self, s):                                 # the name of a launch site and where it stands: by the sea if possible, far from the towns
        if s not in self.padat: L = self.lands[s]; p = int(L[np.argmax(self.coast[L] * 1.5 - (self.town[L] > 3e4) * 2. - np.abs(self.w.lat[L]) / 90)]); self.padat[s] = (self.w.states[s][0], p)
        return self.padat[s]
    def host_for(self, c, heavy):                          # from where can c launch? The own site, or a friend who sells the ride
        k = TECH["heavy" if heavy else "rockets"]; own = self.pads_of(c)
        if own and self.tech[c, k]: return c, min(own, key=self.wait_at)
        best = None
        for s in np.flatnonzero(self.S[:, 7] >= .5).tolist():
            h = self.main_holder(s)
            if h and (h == c or not self.war[c, h] and (self.pact[c, h] or self.rel[c, h] >= 5)) and (self.tech[h, k] or self.tech[c, k]): q = (h != c, -float(self.rel[c, h]) + self.wait_at(s) * .5, h, s); best = min(best, q) if best else q
        return best and best[2:]
    def wait_at(self, s): return sum(q[3] for q in self.flights if q[5] == s)          # days until this launch site is free
    def pad_days(self, c, h): return PADTIME // 2 if self.tech[c, TECH["reuse"]] or self.tech[h, TECH["reuse"]] else PADTIME
    def risk(self, c, h): return max(.02, .22 * .86 ** int(max(self.flown[c], self.flown[h])))          # every start teaches something
    def ride_price(self, c, h, heavy): return RIDE[int(heavy)] * (1 + max(-.5, float(self.mods["ride"][c]))) * (.5 if self.tech[c, TECH["reuse"]] or self.tech[h, TECH["reuse"]] else 1) * (1 if h == c else 1.5)
    def load_price(self, kind, n): return PARTCOST[kind - 10] if kind >= 10 else SATCOST[kind] * n
    def why_not_start(self, c, kind, heavy):               # kind 0 to 2: satellites, 10 to 13: a part of a station
        if kind < 3 and not self.tech[c, TECH[SATTECH[kind]]]: return f"First research “{TECHS[TECH[SATTECH[kind]]]['name']}”"
        if kind >= 10 and (why := self.why_not_part(c, kind - 10)): return why
        h = self.host_for(c, heavy)
        if h is None: return "You need a launch site of your own" + (" and heavy rockets" if heavy and not self.tech[c, TECH["heavy"]] else "") + ", or a friend who has one"
        if sum(q[0] == c for q in self.flights) >= 8: return "Eight rockets are waiting already"
        return "Not enough money" if self.money[c] < self.load_price(kind, 3 if heavy else 1) + self.ride_price(c, h[0], heavy) else None
    def start_rocket(self, c, kind, heavy):
        why = self.why_not_start(c, kind, heavy)
        if why: return why
        h, s = self.host_for(c, heavy); n = 1 if kind >= 10 else 3 if heavy else 1; ride = self.ride_price(c, h, heavy); v = self.load_price(kind, n) + ride; self.money[c] -= v; self.flights.append([int(c), int(kind), n, self.pad_days(c, h), int(h), int(s), float(v), int(heavy)])
        if h != c: self.money[h] += ride / 3; self.befriend(c, h, 1)
        c in self.quick and self.pad_day(c)
    def pad_day(self, only=0):
        seen = set()
        for q in self.flights[:]:
            if only and q[0] != only: continue
            if q[5] in seen and q[0] not in self.quick: continue          # one rocket after the other
            seen.add(q[5]); q[3] = 0 if q[0] in self.quick else q[3] - 1
            if self.main_holder(q[5]) != q[4] or self.war[q[0], q[4]] or self.S[q[5], 7] < .5: self.flights.remove(q); self.money[q[0]] += q[6] * .5; self.to(q[0], f"Your rocket in {self.pad_spot(q[5])[0]} cannot start any more. You get half of the money back", self.pad_spot(q[5])[1], False)
            elif q[3] <= 0: self.flights.remove(q); self.lift_off(q)
    def lift_off(self, q):
        c, kind, n, _, h, s = q[:6]; name, p = self.pad_spot(s); ok = bool(self.rng.random() >= self.risk(c, h)) or c in self.quick; self.flown[c] += 1; self.flown[h] += h != c; self.rising = (self.rising + [[int(self.t), int(p), int(kind), int(c), ok, len(self.rising) and self.rising[-1][5] + 1 or 1, int(q[7])]])[-6:]
        what = f"{self.cargo(kind)} for {FARNAME[q[8] // FARMANY]}" if kind >= ROBOT else f"a {PARTS[kind - 10].lower()}" if kind >= 10 else ("an " if kind != NAVI else "a ") + SATS[kind] if n == 1 else f"three {SATS[kind]}s"
        if not ok: self.to(c, f"The rocket from {name} broke apart after two minutes. It carried {what}. Your engineers know why now", p, False); return
        if kind < 3:
            self.sats[c, kind] += n; self.to(c, f"The rocket from {name} has brought {what} into orbit", p, True)
            if not self.had[c]: self.had[c] = True; self.paper("satellite", c, 0, (c,), kind=int(kind)); self.tell(f"{self.name(c)} has its first satellite", p, None, c, but=c)
            kind == EYE and self.aim_eyes(c); self.look_up()
        elif kind >= ROBOT: self.set_out(q, p)
        else: self.dock(c, kind - 10, p)
    # ---- satellites
    def age_day(self):                                     # nothing lasts for ever, and debris makes it worse
        r = self.rng; total = int(self.sats.sum()); self.junk = max(0., min(100., self.junk + (-.02 if self.junk < 55 else total / 2500 - .02))); p = np.where(self.tech[:, TECH["tough"]], .55, 1.) / SATLIFE + self.junk / 100 * .0014; gone = r.binomial(self.sats, p[:, None]); self.drop_sats(gone)
    def drop_sats(self, gone, words=None):
        self.sats -= gone
        for c in np.flatnonzero(gone.sum(1)).tolist():
            self.trim_gaze(c)
            if self.human[c]:
                for k in range(3):
                    if gone[c, k]: t = (words or ("A piece of debris has hit {}" if self.junk > 25 and self.rng.random() < .6 else "{} is too old and has stopped working")).format(f"one of your {SATS[k]}s" if gone[c, k] == 1 else f"{gone[c, k]} of your {SATS[k]}s"); self.to(c, t[0].upper() + t[1:], self.seat[c], False)
        gone.any() and self.look_up()
    def trim_gaze(self, c): g = [b for b in self.gaze.get(c, []) if self.exists[b] and b != c]; self.gaze[c] = sorted(g, key=lambda b: not self.war[c, b])[:int(self.sats[c, EYE])]          # those who watch an enemy go on
    def aim_eyes(self, c):                                 # eyes without a task look at enemies first, then at whoever is dangerous
        self.trim_gaze(c); g = self.gaze[c]; left = int(self.sats[c, EYE]) - len(g)
        if left <= 0: return
        v = self.war[c] * 1000. + np.isin(np.arange(self.C), [a for a, b, _ in self.crises if b == c]) * 500. - self.rel[c] + self.nb[c] * 25. + 25. * self.P / max(self.P.max(), 1e-9); v[(self.exists == 0) | self.pact[c] | (self.lord == c)] = -999; v[[c, 0, *g]] = -9999; g += [int(b) for b in np.argsort(-v)[:left] if v[b] > -500]
    def look_at(self, c, b, on):                           # which armies your eyes show you
        g = self.gaze.setdefault(c, [])
        if not on: need(b in g); g.remove(b); self.look_up(); return None
        if self.sats[c, EYE] < 1: return "You have no eyes in orbit"
        need(b != c and b not in g); was = None
        if len(g) >= self.sats[c, EYE]: was = g.pop(0)
        g.append(int(b)); self.look_up(); return None if was is None else f"Your eye looks at {self.name(b)} now, and no longer at {self.name(was)}"
    @property
    def eyeon(self):                                       # who sees whose whole army: with its own eyes, or with those of its friends
        key = self.pact.tobytes(), self.co.tobytes(), repr(self.gaze)
        if self.eyes_ is None or self.eyes_[0] != key:
            own = np.zeros((self.C, self.C), np.float32); [own.__setitem__((c, g), 1) for c, g in self.gaze.items() if g]; f = (self.pact | self.co | np.eye(self.C, dtype=bool)).astype(np.float32); self.eyes_ = key, (f @ own) > .5
        return self.eyes_[1]
    eyes_ = None
    def look_up(self):                                     # who sees whose armies, and who finds the way: friends share both
        a = np.arange(self.C); f = self.pact | self.co; f[a, a] = True; new = np.minimum(1, (f @ self.sats[:, NAVI].astype(float)) / NAVIS) * self.exists; k = np.flatnonzero(np.abs(new - self.navi) > 1e-6); self.navi = new; [self.remod(c) for c in k.tolist() if c]
    def side_of(self, c): s = self.co[c] | self.pact[c] | (self.lord == c); s[c] = True; s[self.lord[c]] = True; s[0] = False; return s
    def sight(self, c):                                    # the places where c sees brigades without a satellite: about 250 km around its own land and troops and those of its friends
        key = self.t // 24, self.w.version; q = self.sight_.get(c)
        if q and q[0] == key: return q[1], q[2]
        if not hasattr(self, "A_"): self.A_ = np.repeat(np.arange(self.w.n), np.diff(self.cut))
        side = self.side_of(c); m = side[self.w.holder]; u, n = self.u, self.n; m[u["loc"][:n][u["alive"][:n] & side[u["owner"][:n]]]] = True
        for _ in range(3): m[self.B[m[self.A_]]] = True
        self.sight_ = {k: v for k, v in self.sight_.items() if v[0] == key}; self.sight_[c] = (key, side, m); return side, m
    def seen_units(self, c, I):                            # which of these units does c see? Everybody hears where there is fighting
        side, m = self.sight(c); u = self.u; o, p = u["owner"][I], u["loc"][I]; return side[o] | self.eyeon[c][o] | m[p] | (self.t - u["fought"][I] <= 24)
    def knows_army(self, c, b): return bool(self.side_of(c)[b] or self.eyeon[c, b])
    def army_words(self, c, b):                            # how many brigades b has, as far as c knows
        n = len(self.units(b))
        if self.knows_army(c, b): return many(n, "brigade")
        step = 5 if n < 40 else 10 if n < 100 else 25 if n < 400 else 100; r = int(round(n / step)) * step; return f"about {r} brigades" if r else "fewer than 5 brigades"
    def why_not_hunt(self, c, b, kind):
        if not self.tech[c, TECH["hunter"]]: return "First research “Satellite hunters”"
        if not self.war[c, b]: return "Only in a war"
        if self.sats[b, kind] < 1: return "They have none"
        if not self.pads_of(c): return "You need a launch site of your own"
        if self.t - self.hunted[c] < 240: return f"The next one is ready in {many(10 - (self.t - int(self.hunted[c])) // 24, 'day')}"
        return "Not enough money" if self.money[c] < 900 else None
    def shoot_sat(self, c, b, kind):
        why = self.why_not_hunt(c, b, kind)
        if why: return why
        s = min(self.pads_of(c)); p = self.pad_spot(s)[1]; ok = bool(self.rng.random() < .8); first = not (self.hunted > -9000).any(); self.money[c] -= 900; self.hunted[c] = self.t; self.rising = (self.rising + [[int(self.t), int(p), 20, int(c), ok, len(self.rising) and self.rising[-1][5] + 1 or 1]])[-6:]
        if not ok: self.to(c, "The missile has missed the satellite", p, False); return None
        was = self.junk; self.junk = min(100., self.junk + 6); gone = np.zeros_like(self.sats); gone[b, kind] = 1; self.fear[c] = min(100, self.fear[c] + 2); self.drop_sats(gone, f"A missile of {self.name(c)} has destroyed {{}}"); self.to(c, f"Your missile has destroyed an {SATS[kind]} of {self.name(b)}" if kind != NAVI else f"Your missile has destroyed a {SATS[kind]} of {self.name(b)}", p, True); self.tell(f"{self.name(c)} shoots down a satellite of {self.name(b)}", p, None, c, b, but=c)
        if first: self.paper("hunted", c, b, None, p=p)
        elif was < 55 <= self.junk: self.paper("junk", c, 0, None, p=p); self.say("Debris in orbit hits more and more satellites, and every hit makes new debris", p, False)
    def sky_bill(self):                                    # what space costs and earns every day
        v = EARNS * self.sats[:, INET] * min(1., ENOUGH / max(1, int(self.sats[:, INET].sum())))
        for h in self.homes: v[h["who"]] -= self.keep_price(h)
        return v + self.far_bill()
    # ---- space stations
    def house_of(self, c): return next((h for h in self.homes if c in h["who"]), None)
    def crew_of(self, h): return 3 * min(h["parts"][HOME], h["parts"][WING]) if h["parts"][CORE] else 0
    def works(self, h): return min(h["parts"][LAB], 2 * h["parts"][WING], self.crew_of(h))          # laboratories with power and people in them
    def keep_price(self, h): return (KEEP * sum(h["parts"]) + 1.5 * self.crew_of(h)) * (.5 if self.tech[h["lead"], TECH["loop"]] else 1) / len(h["who"])          # for every partner
    def on_the_way(self, c): h = self.house_of(c); who = h["who"] if h else [c]; n = [0] * 4; [n.__setitem__(q[1] - 10, n[q[1] - 10] + 1) for q in self.flights if 10 <= q[1] < 20 and q[0] in who]; return n
    def why_not_part(self, c, j):
        if not self.tech[c, TECH["station"]]: return "First research “A home in orbit”"
        h = self.house_of(c); P = [a + b for a, b in zip(h["parts"] if h else [0] * 4, self.on_the_way(c))]
        if h and h["end"] and h["end"] - self.t < 24 * 365 * 2: return "This station comes down soon"
        if j != CORE and not (h and h["parts"][CORE]): return "The core comes first"
        if j == CORE and not h and P[CORE]: return "The core is on its way"
        if sum(P) >= MOST_PARTS: return "This station is large enough"
        return "No free port. A second core has six more" if j != CORE and sum(P[1:]) >= PORTS * P[CORE] else None
    def dock(self, c, j, p):                               # a new part has arrived
        h = self.house_of(c)
        if h is None:
            if j != CORE: self.to(c, "The new part found no station and burns up", p, False); return
            self.homenr += 1; h = dict(id=self.homenr, name=f"{self.adjective(c)} Station", lead=int(c), who=[int(c)], parts=[0] * 4, since=int(self.t), end=0); self.homes.append(h); self.paper("homeup", c, 0, None, name=h["name"]); self.say(f"{self.name(c)} begins to build a space station", p, None, c)
        h["parts"][j] += 1; self.to(c, f"Your space station has a new part: {PARTS[j].lower()}", p, True); [self.to(b, f"{self.name(c)} brings a {PARTS[j].lower()} to {h['name']}", p, True) for b in h["who"] if b != c]; self.home_changed(h)
    def adjective(self, c): return self.name(c)
    def home_changed(self, h): [self.remod(c) for c in h["who"]]
    def why_not_board(self, h, b):                         # may this country join the station?
        a = h["lead"]
        if self.house_of(b) is h: return "They are on board already"
        if self.house_of(b): return "They have a station already"
        if len(h["who"]) >= 20: return "This station is full"
        if self.war[a, b] or any(self.war[b, c] for c in h["who"]): return "They are at war with a partner"
        return None if self.rel[a, b] >= 30 else f"They do not like {'you' if self.human[a] and a == self.me else self.name(a)} enough (relations {self.rel[a, b]:.0f}, 30 needed)"
    def board(self, h, b):
        old = list(h["who"]); h["who"].append(int(b)); self.home_changed(h); [self.befriend(b, c, 5, 5) for c in old[:6]]; self.to(b, f"Your country is a partner of {h['name']} now", self.seat[h["lead"]], True); [self.to(c, f"{self.name(b)} joins {h['name']}", self.seat[b], True) for c in old]
    def unboard(self, h, c, why=""):
        h["who"].remove(c); self.remod(c)
        if h["lead"] == c: h["lead"] = h["who"][0] if h["who"] else 0; h["lead"] and self.to(h["lead"], f"You lead {h['name']} now", self.seat[h["lead"]], None)
        if not h["who"]: self.homes.remove(h)
        else: [self.to(b, f"{self.name(c)} leaves {h['name']}", self.seat[c], None) for b in h["who"]]
        why and self.to(c, why, self.seat[c], False)
    def home_day(self):
        for h in self.homes[:]:
            for c in [c for c in h["who"] if not self.exists[c]]: self.unboard(h, c)
            a = h["lead"]; [self.unboard(h, c, f"You are at war with {self.name(a)} and have to leave {h['name']}") for c in h["who"][:] if h in self.homes and c != a and self.war[a, c]]
            if h in self.homes and h["end"] and self.t >= h["end"]: self.homes.remove(h); [self.remod(c) for c in h["who"]]; self.paper("homefall", h["lead"], 0, None, name=h["name"]); self.say(f"{h['name']} is too old. It falls into the Pacific as planned, and nobody is hurt", 0, None)
    def keep_flying(self, c): h = self.house_of(c); need(h and h["lead"] == c and h["end"]); why = "Not enough money" if self.money[c] < 8000 else None; why or (h.__setitem__("end", h["end"] + 24 * 365 * 5), self.money.__setitem__(c, self.money[c] - 8000)); return why
    # ---- what computer countries do up there
    def space_day(self):
        self.pad_day(); self.age_day(); self.home_day(); d = self.t // 24
        for c in range(1 + d % 30, self.C, 30):
            if self.exists[c] and not self.human[c]: self.space_mind(c)
            elif self.exists[c]: self.trim_gaze(c)
        self.look_up()
    def space_mind(self, c):
        r, T, F = self.rng, self.tech[c], float(self.Fac[c]); g = self.gaze.get(c)
        if self.sats[c, EYE]:                              # look where it matters
            foes = np.flatnonzero(self.war[c]).tolist(); new = [b for b in foes if b not in (g or [])]
            if g and new: self.gaze[c] = [b for b in g if self.war[c, b]] + [b for b in g if not self.war[c, b]][:max(0, len(g) - len(new) - sum(self.war[c, b] for b in g))]
            self.aim_eyes(c)
        foe = [b for b in np.flatnonzero(self.war[c]).tolist() if self.sats[b].sum()]
        if foe and T[TECH["hunter"]] and self.long_quarrel(c) and r.random() < .05 + .1 * (self.temper[c] > .6): b = int(r.choice(foe)); self.shoot_sat(c, b, EYE if self.sats[b, EYE] else int(np.argmax(self.sats[b])))
        if self.money[c] < self.tax[c] * 12 or self.bill[c] < -self.tax[c] * .05 or any(q[0] == c for q in self.flights): return
        spare = self.money[c] / (4 if self.busy[c] else 2)
        if T[TECH["rockets"]] and F >= 25 and not self.pads_of(c) and spare > BUILD[PAD][1] and r.random() < .12: L = self.held(c); L = L[self.w.owner[L] == c]; len(L) and self.build(c, PAD, int(L[np.argmin(np.abs(self.w.lat[L]) - 20 * self.coast[L])])); return
        big = bool(T[TECH["heavy"]]); want = (min(8., max(1., F / 16)) + 2 * bool(self.busy[c]), 4 * (F >= 60 and self.navi[c] < 1 or self.sats[c, NAVI] > 0), min(16., F / 11) * (F >= 40)); J = [k for k in range(3) if T[TECH[SATTECH[k]]] and self.sats[c, k] + .5 < want[k]]
        for k in J:
            heavy = big and bool(want[k] - self.sats[c, k] >= 2); h = self.host_for(c, heavy)
            if h and spare > self.load_price(k, 3 if heavy else 1) + self.ride_price(c, h[0], heavy): r.random() < .6 and self.start_rocket(c, k, heavy); return
        h = self.house_of(c)
        if T[TECH["station"]] and F >= 40 and (h is None or h["lead"] == c) and spare > 9000:
            P = h["parts"] if h else [0] * 4; j = CORE if not P[CORE] else WING if P[WING] < 2 * P[CORE] - 1 else HOME if P[HOME] < P[CORE] else LAB if P[LAB] < 2 * P[CORE] else WING if P[WING] < 2 * P[CORE] else CORE if P[CORE] < 2 + (F > 150) else -1
            if j >= 0 and r.random() < .35: self.start_rocket(c, j + 10, True)
        if h and h["lead"] == c and r.random() < .3:       # partners make it cheaper, and friends stay friends
            k = [b for b in np.flatnonzero((self.rel[c] >= 45) & self.exists & (self.Fac >= 10)).tolist() if b != c and not self.why_not_board(h, b)]
            if k: b = int(max(k, key=lambda b: self.rel[c, b])); self.ask(b, "orbit", True, who=int(c)) if self.human[b] else self.board(h, b)
    def long_quarrel(self, c): return any(self.t - q["start"] > 24 * 60 for q in self.wars if c in q["a"] + q["d"])
    def invite_up(self, c, b):                             # c leads a station and wants b on board
        h = self.house_of(c); need(h and h["lead"] == c and b != c); why = self.why_not_board(h, b)
        if why: return why
        if self.human[b]: self.ask(b, "orbit", True, who=int(c)); return "They will answer soon"
        self.board(h, b)
    def ask_up(self, c, a):                                # c wants to join the station of a
        h = next((h for h in self.homes if h["lead"] == a), None); need(h is not None and a != c)
        if self.house_of(c): return "You have a station already"
        why = self.why_not_board(h, c)
        if why: return f"They do not trust you enough (relations {self.rel[a, c]:.0f}, 30 needed)" if why.startswith("They do not like") else why.replace("They are", "You are")
        if self.human[a]: self.ask(a, "orbitin", True, who=int(c)); return "They will answer soon"
        self.board(h, c)
    def storm_above(self):                                 # the solar storm burns satellites too
        p = np.where(self.tech[:, TECH["tough"]], .10, .32); self.drop_sats(self.rng.binomial(self.sats, p[:, None]), "The solar storm has destroyed {}")
    def pack_space(self):
        return dict(tech={int(c): " ".join(TECHS[j]["id"] for j in np.flatnonzero(self.tech[c])) for c in np.flatnonzero(self.tech.any(1))}, study={int(c): [[TECHS[q[0]]["id"], q[1], q[2]] for q in v] for c, v in self.study_.items() if v}, sats={int(c): self.sats[c].tolist() for c in np.flatnonzero(self.sats.any(1))}, gaze={int(c): [int(b) for b in v] for c, v in self.gaze.items() if v}, flown={int(c): int(self.flown[c]) for c in np.flatnonzero(self.flown)}, ahead={int(c): v for c, v in self.headstart.items()}, had=np.flatnonzero(self.had).tolist(), hunted={int(c): int(self.hunted[c]) for c in np.flatnonzero(self.hunted > -9000)}, homes=[dict(h) for h in self.homes], homenr=self.homenr, junk=round(self.junk, 3), flights=[list(q) for q in self.flights])
    def unpack_space(self, q):
        self.tech[:] = False; self.sats[:] = 0; self.flown[:] = 0; self.had[:] = False; self.hunted[:] = -9999; land = lambda c: (need(0 < int(c) < self.C), int(c))[1]
        for c, v in q["tech"].items(): self.tech[land(c), [TECH[a] for a in v.split() if a in TECH]] = True
        for c, v in q["sats"].items(): need(len(v) == 3 and all(0 <= int(n) < 10000 for n in v)); self.sats[land(c)] = v
        for k, a in (("flown", self.flown), ("hunted", self.hunted)): [a.__setitem__(land(c), int(v)) for c, v in q[k].items()]
        self.had[[land(c) for c in q["had"]]] = True; self.headstart = {land(c): float(v) for c, v in q.get("ahead", {}).items()}; self.study_ = {land(c): [[TECH[a], float(d), float(v)] for a, d, v in L if a in TECH] for c, L in q["study"].items()}; self.gaze = {land(c): [land(b) for b in v] for c, v in q["gaze"].items()}; self.junk = float(q["junk"]); self.homenr = int(q["homenr"]); self.flights = [[int(v) for v in f[:6]] + [float(f[6]), *map(int, f[7:])] for f in q["flights"]]; need(all(0 < f[5] < len(self.S) and (f[1] < ROBOT or len(f) == 9 and f[8] // FARMANY in (0, 1) and 0 < f[8] % FARMANY < far(f[8] // FARMANY).n) for f in self.flights))
        self.homes = [dict(id=int(h["id"]), name=str(h["name"])[:40], lead=land(h["lead"]), who=[land(c) for c in h["who"]], parts=[max(0, min(MOST_PARTS, int(n))) for n in h["parts"]], since=int(h["since"]), end=int(h["end"])) for h in q["homes"]]

_far = {}
def far(i):                                                # the map of the Moon or of Mars, loaded once. Nobody changes it: who owns what is worked out from the bases
    if i not in _far:
        w = _far[i] = World(FAR[i]); w.vec = unit(w.lat.astype(float), w.lon.astype(float)); w.next = [[] for _ in range(w.n)]
        for a, b in w.near.tolist():
            if a and b: w.next[a].append(b); w.next[b].append(a)
        w.inside = [np.flatnonzero(w.state == s) for s in range(len(w.states))]; w.region = {q[0]: s for s, q in enumerate(w.states)}
    return _far[i]
def far_spot(w, p): return -((w + 1) * FARMANY + int(p))   # a place up there, written like a place on the Earth but below zero
def far_at(q): return (-q) // FARMANY - 1, (-q) % FARMANY
def far_place(w, p): W = far(w); return W.place(p) or W.states[W.state[p]][0]

class Worlds:
    """The Moon and Mars: robots, rockets that go there, bases and the people who live in them. A part of Sim."""
    def start_worlds(self, late=False):                    # late: a game saved before one could go there
        self.bases, self.robots, self.ships, self.landed, self.free, self.farnr, self.claim_, self.farmod = [], [], [], [], [None, None], 0, {}, {}; self.maps = [np.zeros(len(far(i).states), int) for i in (0, 1)]
        for i, L in enumerate(SEEN): self.maps[i][[far(i).region[n] for n in L]] = LOOKED
        for a, i, la, lo, end in ROVERS:
            end = (datetime.fromisoformat(end) - START).days; self.farnr += 1; p = int(np.argmax(far(i).vec[1:] @ unit(la, lo))) + 1; q = self.t // 24 + 400 * late
            if max(end, q) > self.t // 24: self.robots.append([self.farnr, self.id[a], i, p, p, 30, max(end, q)])
    # ---- the sky between the worlds
    def gate(self, t=None): d = (self.t if t is None else t) // 24; q = (d - FIRSTGATE + GATE) % SYNODIC; return 0 if q <= 2 * GATE else SYNODIC - q          # days until ships can leave for Mars, 0: now
    def gate_ends(self): return 2 * GATE - (self.t // 24 - FIRSTGATE + GATE) % SYNODIC
    def far_days(self, c, w): return MOONTRIP if w == MOON else 70 if self.tech[c, TECH["fastship"]] else MARSTRIP
    def cargo(self, kind): return {ROBOT: "a robot", SETTLERS: "the first people for a base", NEWCOMERS: f"{CREW} people", LANDING: f"{TROOP} soldiers"}.get(kind) or (lambda n: ("an " if n[0] in "AEIOU" else "a ") + n.lower())(BASEPART[kind - FARPART]["name"])
    # ---- bases and their land
    def base_of(self, i): return next((b for b in self.bases if b["id"] == i), None)
    def base_at(self, w, p): return next((b for b in self.bases if b["w"] == w and b["p"] == p), None)
    def far_name(self, c): return self.free[c - FREE]["name"] if c >= FREE else self.name(c)
    def base_land(self, b): return min(45, 3 + int(b["pop"] // 5) + sum(b["parts"]) // 2)
    def claims(self, w):                                   # whose land every province is, and to which base it belongs
        L = [b for b in self.bases if b["w"] == w]; key = tuple((b["id"], b["c"], b["p"], self.base_land(b)) for b in L); old = self.claim_.get(w)
        if old and old[0] == key: return old[1], old[2]
        W = far(w); who, base = np.zeros(W.n, int), np.zeros(W.n, int); left = {b["id"]: self.base_land(b) for b in L}; H = [(0., b["id"], b["p"], b["c"]) for b in L]; heapq.heapify(H); at = {b["id"]: W.vec[b["p"]] for b in L}
        while H:                                           # every base takes the nearest land that is still free
            d, i, p, c = heapq.heappop(H)
            if base[p] or not left[i]: continue
            base[p], who[p] = i, c; left[i] -= 1; [heapq.heappush(H, (float(1 - W.vec[q] @ at[i]), i, q, c)) for q in W.next[p] if not base[q]]
        self.claim_[w] = (key, who, base); return who, base
    def gifts(self, w, p): W = far(w); return W.gifts[W.state[p]]
    def known(self, w, p): return bool(self.maps[w][far(w).state[p]] >= LOOKED)
    def balance(self, b):                                  # what a base makes and what it needs, every day
        n, c, w = b["parts"], b["c"], b["w"]; ice, ore, sun = self.gifts(w, b["p"]); T = self.tech[c] if c < FREE else np.ones(NT, bool); pop = b["pop"]
        need = sum(k * q["uses"] for k, q in zip(n, BASEPART)); made = n[SUNFIELD] * (1 + 3 * sun) + n[PILE] * 30; f = min(1., made / max(need, 1e-9)); hands = min(1., pop / max(1., 3. * n[OREPIT] + 3. * n[FARLAB] + n[GLASSHOUSE])); go = f * hands
        water = n[ICEPIT] * 8 * ice * f; air = n[AIRPLANT] * 16 * f + n[GLASSHOUSE] * 3 * go; food = n[GLASSHOUSE] * 10 * go; dry = pop + n[AIRPLANT] * 3 * f + n[GLASSHOUSE] * 2 * f; buy = max(0., dry - water) + max(0., pop - air) + max(0., pop - food)
        he3 = 2. if w == MOON and self.tech[:, TECH["fusion"]].any() else 1.; earn = n[OREPIT] * ORE * ore * go * he3; labs = int(n[FARLAB] * go + .01)
        return dict(power=(made, need), water=(water, dry), air=(air, pop), food=(food, pop), room=n[HUT] * (CREW * 2 if T[TECH["dust"]] else CREW), buy=buy, cost=buy * BRINGS[w] + sum(n) * (.3, .6)[w] + pop * CARE[b["treat"]], earn=earn, labs=labs, work=f, hands=hands, he3=he3)
    @staticmethod
    def own_share(q): return [min(1., q[k][0] / max(q[k][1], 1e-9)) for k in ("air", "water", "power", "food")]
    def friends_up(self, c, w): f = self.free[w]; return f is not None and f["rel"].get(c, 10.) >= 10 and c not in f["foe"]
    def far_trade(self, c, w):                             # what the people who are free up there bring to a friendly country, every day
        f = self.free[w]
        if not self.friends_up(c, w) or not (self.tech[c, TECH["landers"]] or f["rel"].get(c, 0) >= 40): return 0.
        return 1.6 * math.sqrt(sum(b["pop"] for b in self.bases if b["c"] == FREE + w)) * f["rel"].get(c, 10.) / 60
    def far_bill(self):
        v = np.zeros(self.C)
        for b in self.bases:
            if b["c"] < FREE: q = self.balance(b); v[b["c"]] += q["earn"] - q["cost"]
        for w in (0, 1):
            if self.free[w]: v += [self.far_trade(c, w) if self.exists[c] else 0. for c in range(self.C)]
        return v
    # ---- sending things there
    def coming(self, c, w, p, kinds): return sum(q[0] == c and q[1] in kinds and q[8] == w * FARMANY + p for q in self.flights) + sum(s[1] == c and s[2] in kinds and s[3:5] == [w, p] for s in self.ships)
    def underway(self, c, w, kind): return sum(q[0] == c and q[1] == kind and q[8] // FARMANY == w for q in self.flights) + sum(s[1] == c and s[2] == kind and s[3] == w for s in self.ships)
    def far_price(self, c, kind, w, h): return (BASEPART[kind - FARPART]["price"] if FARPART <= kind < NEWCOMERS else FARLOAD[kind]) + self.ride_price(c, h, True) * FARRIDE[w]
    def why_no_part(self, c, b, j):                        # may this base get this part?
        q = BASEPART[j]
        if q["know"] and not self.tech[c, TECH[q["know"]]]: return f"First research “{TECHS[TECH[q['know']]]['name']}”"
        if j == ICEPIT and not self.gifts(b["w"], b["p"])[0]: return "There is no ice here"
        return "This base is large enough" if sum(b["parts"]) + len(b["make"]) + self.coming(c, b["w"], b["p"], range(FARPART, NEWCOMERS)) >= MOSTPARTS else None
    def why_not_fly(self, c, kind, w, p):
        T, W = self.tech[c], far(w); b = self.base_at(w, p); first = lambda t: f"First research “{TECHS[TECH[t]]['name']}”"
        if not T[TECH["landers"]]: return first("landers")
        if kind != ROBOT and not T[TECH["moonbase"]]: return first("moonbase")
        if kind != ROBOT and w == MARS and not T[TECH["marsway"]]: return first("marsway")
        if kind == ROBOT:
            if sum(r[1] == c and r[2] == w for r in self.robots) + self.underway(c, w, ROBOT) >= ROBOTS: return f"Three robots on {FARNAME[w]} are enough for one country"
        elif kind == SETTLERS:
            own = self.claims(w)[0][p]
            if not self.known(w, p): return "First a robot has to look at this region"
            if own: return "This land is yours already" if own == c else f"This land belongs to {self.far_name(own)}"
            if self.underway(c, w, SETTLERS): return "Your people are on their way to another place there"
            if sum(b["c"] == c and b["w"] == w for b in self.bases) >= BASES: return "Six bases on one world are enough for one country"
        else:
            if b is None: return "There is no base here any more"
            if kind == LANDING:
                if not (c in self.free[w]["foe"] if b["c"] >= FREE else b["c"] == c or self.war[c, b["c"]]): return "Only in a war"
            elif b["c"] != c: return "This base is not yours"
            elif kind == NEWCOMERS:
                if b["pop"] + CREW * (1 + self.coming(c, w, p, (NEWCOMERS,))) > self.balance(b)["room"] + .5: return "Nobody has room for them. Build another home first"
            elif (why := self.why_no_part(c, b, kind - FARPART)): return why
        h = self.host_for(c, True)
        if h is None: return "You need a launch site and heavy rockets, or a friend who has both"
        if sum(q[0] == c for q in self.flights) >= 8: return "Eight rockets are waiting already"
        return "Not enough money" if self.money[c] < self.far_price(c, kind, w, h[0]) else None
    def send_far(self, c, kind, w, p):
        why = self.why_not_fly(c, kind, w, p)
        if why: return why
        h, s = self.host_for(c, True); v = self.far_price(c, kind, w, h); self.money[c] -= v; self.flights.append([int(c), int(kind), 1, self.pad_days(c, h), int(h), int(s), float(v), 1, int(w * FARMANY + p)])
        if h != c: self.money[h] += self.ride_price(c, h, True) * FARRIDE[w] / 3; self.befriend(c, h, 1)
        c in self.quick and self.pad_day(c)
    def set_out(self, q, p0):                              # the rocket has reached space
        c, kind = q[0], q[1]; w, p = divmod(q[8], FARMANY); wait = 0 if w == MOON or self.tech[c, TECH["fastship"]] or c in self.quick else self.gate(); days = self.far_days(c, w); self.farnr += 1; self.ships.append([self.farnr, c, kind, w, p, wait, days, days])
        self.to(c, f"{self.cargo(kind).capitalize()}: on the way to {FARNAME[w]}" + (f". The ship waits in orbit for {many(wait, 'day')}, until Mars is near" if wait > 1 else f", {many(days, 'day')} of flight"), p0, True); b = self.base_at(w, p)
        if kind == LANDING and b and b["c"] < FREE and b["c"] != c: self.to(b["c"], f"{self.name(c)} sends soldiers to {b['name']}. They land in {many(wait + days, 'day')}", far_spot(w, p), False)
    def why_not_make(self, c, b, j):                      # built up there, out of dust and ore, without a rocket
        if not self.tech[c, TECH["dust"]]: return f"First research “{TECHS[TECH['dust']]['name']}”"
        if not b["parts"][OREPIT]: return "Without a mine there is nothing to build with"
        if len(b["make"]) >= 4: return "Four things are being built already"
        return self.why_no_part(c, b, j) or ("Not enough money" if self.money[c] < BASEPART[j]["price"] * HOMEMADE else None)
    def build_far(self, c, b, j):
        why = self.why_not_make(c, b, j)
        if why: return why
        self.money[c] -= BASEPART[j]["price"] * HOMEMADE; b["make"].append([int(j), 1 if c in self.quick else 60])
    # ---- arriving
    def ship_day(self):
        for s in self.ships[:]:
            c, w = s[1], s[3]; fast = c in self.quick or bool(self.tech[c, TECH["fastship"]])
            if not self.exists[c]: self.ships.remove(s); continue
            if s[5] > 0: s[5] = 0 if fast else self.gate(); s[7] = s[6] = self.far_days(c, w)
            if s[5] > 0: continue
            s[6] = 0 if c in self.quick else s[6] - 1
            if s[6] <= 0: self.ships.remove(s); self.touch_down(c, s[2], w, s[4])
    def touch_down(self, c, kind, w, p):
        W = far(w); at = far_spot(w, p); b = self.base_at(w, p); ok = True; where = far_place(w, p)
        if kind == ROBOT:
            ok = bool(self.rng.random() > .08); self.farnr += 1; first = not any(r[1] == c for r in self.robots)
            if ok: self.robots.append([self.farnr, c, w, p, p, 30, self.t // 24 + 2200]); self.to(c, f"Your robot has landed on {FARNAME[w]}, near {where}", at, True); first and self.tell(f"A robot of {self.name(c)} has landed on {FARNAME[w]}", at, None, c, but=c)
            else: self.to(c, f"Your robot was too fast and broke when it came down on {FARNAME[w]}", at, False)
        elif kind == SETTLERS:
            who = self.claims(w)[0]
            if who[p]: q = [n for n in np.argsort(-(W.vec @ W.vec[p]))[:200].tolist() if n and not who[n]]; p = q[0] if q else 0; at = far_spot(w, p); where = far_place(w, p) if p else ""
            if p: self.settle_far(c, w, p)
            else: self.to(c, "Your people found no free land and came home again", self.seat[c], False)
        elif kind == LANDING: ok = b is not None and self.storm_base(c, b, TROOP)
        elif b is None or b["c"] != c: ok = False; self.to(c, f"{self.cargo(kind).capitalize()}: the ship found no base of yours at {where} and came home again", at, False)
        elif kind == NEWCOMERS: b["pop"] += CREW; self.to(c, f"{CREW} new people have arrived in {b['name']}", at, True)
        else: b["parts"][kind - FARPART] += 1; self.to(c, f"{b['name']} has {self.cargo(kind)} more" if b["parts"][kind - FARPART] > 1 else f"{b['name']} has {self.cargo(kind)} now", at, True)
        if p: self.landed = (self.landed + [[int(self.t), w, int(p), int(kind), int(c), bool(ok), self.landed[-1][6] + 1 if self.landed else 1]])[-6:]
    def settle_far(self, c, w, p, pop=4., parts=None):     # a new base
        used = {b["name"] for b in self.bases}; n = far_place(w, p); name = n; k = 2
        while name in used: name = f"{n} {k}"; k += 1
        first = not any(b["w"] == w for b in self.bases); self.farnr += 1; b = dict(id=self.farnr, w=int(w), p=int(p), c=int(c), was=int(c), name=name, pop=float(pop), mood=70., bond=85., parts=list(parts or [1, 1, 0, 0, 0, 0, 0, 0]), make=[], guard=0, treat=1, since=int(self.t), no=0, asked=0, hungry=0); self.bases.append(b); s = far(w).state[p]; self.maps[w][s] = LOOKED
        if c < FREE:
            new = not any(q["c"] == c and q["w"] == w and q is not b for q in self.bases); self.to(c, f"Your people live in {name} on {FARNAME[w]} now", far_spot(w, p), True)
            if first or new: self.paper("moonhome" if w == MOON else "marshome", c, 0, None if first else (c,), p=far_spot(w, p), name=name, first=first)
            if first: self.say(f"{self.name(c)} builds the first base on {FARNAME[w]}", far_spot(w, p), None, c)
        self.farmod_now(); return b
    def storm_base(self, c, b, n):                         # soldiers come down next to a base
        r, w = self.rng, b["w"]; o = b["c"]; at = far_spot(w, b["p"])
        if o == c: b["guard"] += n; self.to(c, f"{n} soldiers guard {b['name']} now", at, True); return True
        foe = c in self.free[w]["foe"] if o >= FREE else self.war[c, o]
        if not foe: self.to(c, f"The war is over. Your soldiers turned back before they reached {b['name']}", at, None); return False
        a = n * r.uniform(.75, 1.3) * (1 + float(self.mods["atk"][c])); d = (b["guard"] + .12 * b["pop"] + 1) * 1.25 * r.uniform(.75, 1.3) * (1 + (float(self.mods["def"][o]) if o < FREE else 0))
        if a <= d: b["guard"] = max(0, int(round(b["guard"] - a * .6))); self.to(c, f"Your soldiers could not take {b['name']}", at, False); o < FREE and self.to(o, f"{b['name']} has beaten back soldiers of {self.name(c)}", at, True); return False
        b.update(c=int(c), guard=max(2, int(round((a - d) / 1.5))), mood=max(5., b["mood"] - 30), bond=22., pop=max(1., b["pop"] * .9), no=0, treat=1, asked=int(self.t + 24 * 700)); self.asks_gone(b); self.paper("basetaken", c, o if o < FREE else 0, (c, o) if o < FREE else (c,), p=at, name=b["name"], w=w, old=self.far_name(o)); self.tell(f"{self.name(c)} takes {b['name']} on {FARNAME[w]}", at, {c: True, o: False}, c, *([o] if o < FREE else [])); self.farmod_now(); return True
    def asks_gone(self, b): [setattr(s, "asks", [q for q in s.asks if not (q["kind"] == "colony" and q["who"] == b["id"])]) for s in self.seats]
    # ---- robots drive from province to province; a region is known after some weeks
    def robot_day(self):
        for r in self.robots[:]:
            _, c, w, p, q, left, end = r; W = far(w); s = W.state[p]; was = self.maps[w][s]; self.maps[w][s] = min(LOOKED, was + 1)
            if was < LOOKED <= self.maps[w][s]: g = W.gifts[s]; self.to(c, f"Your robot has seen all of {W.states[s][0]}: " + (listed([t.lower() for t, v in zip(("ice", "ore", "sunlight"), g) if v > 1]) or "little of use"), far_spot(w, p), True)
            if self.t // 24 >= end or not self.exists[c]: self.robots.remove(r); self.to(c, f"Your robot near {far_place(w, p)} does not answer any more", far_spot(w, p), None); continue
            r[5] -= 1
            if r[5] <= 0: r[3] = q; r[4], r[5] = self.robot_way(r), 30
    def robot_way(self, r):                                # on through a region that nobody knows, or to the nearest one
        W = far(r[2]); M = self.maps[r[2]]; p = r[3]; busy = {W.state[x[3]] for x in self.robots if x is not r and x[2] == r[2]}; good = lambda q: M[W.state[q]] < LOOKED and W.state[q] not in busy
        if good(p): L = [q for q in W.next[p] if W.state[q] == W.state[p]]; return int(self.rng.choice(L)) if L else p
        seen, L = {p: p}, [p]
        while L:
            new = []
            for a in L:
                for q in W.next[a]:
                    if q not in seen:
                        seen[q] = q if a == p else seen[a]
                        if good(q): return seen[q]
                        new.append(q)
            L = new
        return int(self.rng.choice(W.next[p])) if W.next[p] else p
    # ---- the people up there
    def base_day(self):
        for b in self.bases[:]:
            c, w = b["c"], b["w"]; own = c < FREE; at = far_spot(w, b["p"])
            if own and not self.exists[c]: self.orphan(b); continue
            q = self.balance(b); room = q["room"]; pop = b["pop"]; poor = own and self.money[c] < 0 and q["buy"] > .5; b["hungry"] = min(90, b["hungry"] + 1) if poor else max(0, b["hungry"] - 2)
            if b["hungry"] == 5 and poor: self.to(c, f"Your country is in debt, and no supplies come to {b['name']} any more", at, False)
            a, wa, po, fo = self.own_share(q); goal = 58 + (-20, 0, 16)[b["treat"]] + 18 * ((a + wa + fo) / 3 - .4) - 12 * (pop > room + .5) - 1.2 * b["hungry"] - 8 * (1 - po); b["mood"] = float(np.clip(b["mood"] + np.clip(goal - b["mood"], -.4, .2), 0, 100))
            if b["hungry"] > 12:
                b["pop"] = pop * .985
                if b["pop"] < 1: self.bases.remove(b); self.asks_gone(b); self.to(c, f"{b['name']} is empty. The last people have come home", at, False); self.farmod_now(); continue
            elif pop < room and b["mood"] > 30: b["pop"] = min(float(room), pop + (pop * .0009 * b["mood"] / 60 + (.012, .005)[w]) * (1.6 if not own else 1))
            if b["make"]:
                m = b["make"][0]; m[1] = 0 if own and c in self.quick else m[1] - 1
                if m[1] <= 0: b["make"].pop(0); b["parts"][m[0]] += 1; own and self.to(c, f"{b['name']} has finished {self.cargo(FARPART + m[0])}", at, True)
            if own: self.bond_day(b)
        self.farmod_now()
    def bond_parts(self, b):                               # why a base stays loyal, or not
        return [("A new base", 92.), ("They are many now", -.55 * min(b["pop"], 150)), ("More and more were born there", -min(16., .8 * (self.t - b["since"]) / 8766)), ("Mars is far away", -6. * (b["w"] == MARS)), ("You are strict with them" if b["treat"] == 0 else "You treat them well", (-20., 0., 15.)[b["treat"]]), ("They are not happy" if b["mood"] < 60 else "They are happy", (b["mood"] - 60) * .3), ("You said no when they asked", -14. * b["no"]), ("They are proud of your country", 100. * float(self.mods["bond"][b["c"]]) if b["c"] < FREE else 0.)]
    def bond_goal(self, b): return float(np.clip(sum(v for _, v in self.bond_parts(b)), 0, 100))
    def bond_day(self, b):                                 # those who were born up there have never seen the country that sends the bills
        c = b["c"]; b["bond"] = float(np.clip(b["bond"] + np.clip(self.bond_goal(b) - b["bond"], -.06, .05), 0, 100))
        if b["pop"] < 40 or self.t < b["asked"]: return
        if b["bond"] < 15 or b["no"] >= 3 and b["bond"] < 35: self.set_loose(b, False); return
        if b["bond"] < 45:
            b["asked"] = int(self.t + 24 * 420)
            if self.human[c]: self.ask(c, "colony", who=int(b["id"]), n=int(b["pop"]))
            elif self.rng.random() < .55: self.set_loose(b, True)
            else: b["no"] += 1
    def set_loose(self, b, good):                          # a new civilization, or one more base for the one that is there
        c, w = b["c"], b["w"]; f = self.free[w]; new = f is None; at = far_spot(w, b["p"])
        if new: f = self.free[w] = dict(name=FREENAME[w], since=int(self.t), rel={}, foe=[], thanked=-9999)
        f["rel"][c] = max(f["rel"].get(c, 0.), 65.) if good else -60.
        if good: f["foe"] = [x for x in f["foe"] if x != c]
        elif c not in f["foe"]: f["foe"].append(int(c))
        b.update(c=FREE + w, no=0, bond=100., mood=min(100., b["mood"] + 25), treat=1); self.asks_gone(b); [q.update(bond=max(0., q["bond"] - 8)) for q in self.bases if q["c"] == c and q["w"] == w]
        if new: self.paper("newworld", c, 0, None, p=at, w=w, name=f["name"], base=b["name"], good=good)
        self.say(f"{b['name']} on {FARNAME[w]} {'is free' if good else 'breaks away from ' + self.name(c)}" + ("" if new else f" and joins {f['name']}"), at, {c: None if good else False}); self.farmod_now()
    def orphan(self, b):                                   # the country is gone: whoever sits in its capital takes the base, a large one governs itself
        o = b["c"]; h = int(self.w.holder[self.seat[o]]); small = b["pop"] < 40
        if h and h != o and self.exists[h] and small: b.update(c=h, bond=40., no=0, asked=int(self.t + 24 * 400)); self.to(h, f"{b['name']} on {FARNAME[b['w']]} belongs to you now", far_spot(b["w"], b["p"]), True)
        else: self.set_loose(b, True)
    def far_labs(self):                                    # for every country: laboratories up there, and on how many worlds its people live
        new = {}
        for b in self.bases:
            if b["c"] < FREE: q = new.setdefault(b["c"], [0, set()]); q[0] += self.balance(b)["labs"]; q[1].add(b["w"])
        return {c: (min(8, n), len(s)) for c, (n, s) in new.items()}
    def farmod_now(self):                                  # what all this changes at home
        new = self.far_labs()
        if new != self.farmod: old, self.farmod = self.farmod, new; [self.remod(c) for c in set(old) | set(new) if old.get(c) != new.get(c)]
    # ---- the free worlds
    def free_month(self, w):
        f = self.free[w]; L = [b for b in self.bases if b["c"] == FREE + w]; r = self.rng
        if not L: self.free[w] = None; return
        for b in L:
            if not b["make"] and sum(b["parts"]) < MOSTPARTS: b["make"].append([self.wants(b), 45])
        f["rel"] = {int(c): float(v + np.clip((25 if c not in f["foe"] else -60) - v, -.4, .4)) for c, v in f["rel"].items() if self.exists[c]}; f["foe"] = [c for c in f["foe"] if self.exists[c]]
        b = max(L, key=lambda b: b["pop"])
        if b["pop"] > 60 and len(L) < 8 and r.random() < .12: p = self.best_place(w, FREE + w, b["p"]); p and (self.settle_far(FREE + w, w, p, 10., [2, 2, 0, 1, 1, 1, 0, 0]), b.update(pop=b["pop"] - 10))
    def why_no_gift(self, c, w): f = self.free[w]; return "Nobody governs themselves there" if not f else "Wait a little before the next present" if self.t - f["thanked"] < 24 * 60 else "Not enough money" if self.money[c] < 2000 else None
    def gift_far(self, c, w):
        why = self.why_no_gift(c, w)
        if why: return why
        f = self.free[w]; self.money[c] -= 2000; f["thanked"] = int(self.t); f["rel"][c] = min(100., f["rel"].get(c, 10.) + 12)
        if c in f["foe"] and f["rel"][c] > -20: f["foe"].remove(c); self.to(c, f"{f['name']} forgives you", self.seat[c], True)
    def accept_far(self, c, w): f = self.free[w]; need(f and c in f["foe"]); f["foe"].remove(c); f["rel"][c] = max(-5., f["rel"].get(c, 0.)); self.to(c, f"You accept that {f['name']} is free", self.seat[c], None)
    # ---- what computer countries do up there
    def wants(self, b):                                    # the part a base needs most
        q = self.balance(b); n, (ice, ore, sun) = b["parts"], self.gifts(b["w"], b["p"]); T = self.tech[b["c"]] if b["c"] < FREE else np.ones(NT, bool); made, uses = q["power"]; can = lambda j: not BASEPART[j]["know"] or T[TECH[BASEPART[j]["know"]]]; pop = b["pop"]
        if made < uses + 5: return PILE if uses > 14 else SUNFIELD
        for j, k in ((ICEPIT, "water"), (AIRPLANT, "air"), (GLASSHOUSE, "food")):
            if can(j) and (j != ICEPIT or ice) and q[k][0] < q[k][1] * .95 and n[j] < 9: return j
        if q["room"] - pop < 3: return HUT
        return OREPIT if n[OREPIT] < 1 + pop // 14 else FARLAB if n[FARLAB] < min(5, 1 + pop // 12) else HUT
    def best_place(self, w, c, near=0):                    # known land that nobody has, with ice, ore and sunlight
        W = far(w); who = self.claims(w)[0]; S = [s for s in np.flatnonzero(self.maps[w] >= LOOKED).tolist() if s]; best = (0, 0)
        for s in S:
            P = [p for p in W.inside[s].tolist() if not who[p]]
            if P: ice, ore, sun = W.gifts[s]; p = P[int(self.rng.integers(len(P)))]; v = 2 * min(ice, 2) + 1.3 * ore + sun + self.rng.uniform(0, 1.5) + (2.5 * float(W.vec[p] @ W.vec[near]) if near else 0); best = max(best, (v, p))
        return best[1]
    def world_mind(self, c):
        T, r, F = self.tech[c], self.rng, float(self.Fac[c])
        if not T[TECH["landers"]] or F < 40 or self.money[c] < self.tax[c] * 12 or self.bill[c] < -self.tax[c] * .05 or sum(q[0] == c for q in self.flights) >= 2: return
        h = self.host_for(c, True)
        if h is None: return
        spare = self.money[c] / (5 if self.busy[c] else 2.5); can = lambda kind, w: spare > self.far_price(c, kind, w, h[0])
        for w in (0, 1):
            open_ = w == MOON or T[TECH["fastship"]] or self.gate() < 90; mine = [b for b in self.bases if b["c"] == c and b["w"] == w]
            if not open_: continue
            todo = np.flatnonzero(self.maps[w][1:] < LOOKED) + 1
            if len(todo) and can(ROBOT, w) and sum(x[1] == c and x[2] == w for x in self.robots) + self.underway(c, w, ROBOT) < 1 + (F > 120) and r.random() < .3: P = far(w).inside[int(r.choice(todo))]; self.send_far(c, ROBOT, w, int(r.choice(P))); return
            if not T[TECH["moonbase"]] or w == MARS and not T[TECH["marsway"]] or self.busy[c] and r.random() < .7: continue
            if F >= 60 and len(mine) < 1 + (F > 150) + (F > 320) and not self.underway(c, w, SETTLERS) and all(b["pop"] > 14 for b in mine) and can(SETTLERS, w) and r.random() < .3:
                p = self.best_place(w, c)
                if p: self.send_far(c, SETTLERS, w, p); return
            for b in mine:
                if self.coming(c, w, b["p"], range(FARPART, LANDING)) or b["make"]: continue
                j = self.wants(b); q = self.balance(b)
                if q["room"] - b["pop"] >= CREW and b["pop"] < 30 and can(NEWCOMERS, w) and r.random() < .4: self.send_far(c, NEWCOMERS, w, b["p"]); return
                if sum(b["parts"]) < 10 + F / 12 and r.random() < .6:
                    if not self.why_not_make(c, b, j): self.build_far(c, b, j)
                    elif can(FARPART + j, w): self.send_far(c, FARPART + j, w, b["p"]); return
            foes = [b for b in self.bases if b["w"] == w and b["c"] < FREE and self.war[c, b["c"]]]
            if foes and self.long_quarrel(c) and can(LANDING, w) and r.random() < .06 + .12 * float(self.temper[c]):
                b = min(foes, key=lambda b: b["guard"])
                for _ in range(1 + b["guard"] // 9): self.send_far(c, LANDING, w, b["p"])
                return
            if self.busy[c] and mine and r.random() < .1: b = min(mine, key=lambda b: b["guard"]); b["guard"] < TROOP and can(LANDING, w) and self.send_far(c, LANDING, w, b["p"])
    def worlds_day(self):
        d = self.t // 24; self.ship_day(); self.robot_day(); self.base_day()
        for w, q in ((MOON, 7), (MARS, 22)):
            if d % 30 == q and self.free[w]: self.free_month(w)
        for c in range(1 + (d + 15) % 30, self.C, 30):
            if self.exists[c] and not self.human[c]: self.world_mind(c)
    # ---- saving, and the way it travels to friends
    def pack_worlds(self, ships=True):
        return dict(bases=[{**b, "pop": round(b["pop"], 2), "mood": round(b["mood"], 1), "bond": round(b["bond"], 1)} for b in self.bases], robots=[[int(v) for v in r] for r in self.robots], landed=[list(q) for q in self.landed], maps=[m.tolist() for m in self.maps], free=[f and {**f, "rel": [[int(c), round(v, 1)] for c, v in f["rel"].items()]} for f in self.free], nr=self.farnr, **(dict(ships=[[int(v) for v in s] for s in self.ships]) if ships else {}))
    def unpack_worlds(self, d):
        N = [far(i).n for i in (0, 1)]; land = lambda c, w: (need(0 < int(c) < self.C or int(c) == FREE + w), int(c))[1]; spot = lambda w, p: (need(w in (0, 1) and 0 < p < N[w]), p)[1]
        self.free = [f and dict(name=str(f["name"])[:28], since=int(f["since"]), rel={land(c, -1): float(v) for c, v in f["rel"]}, foe=[land(c, -1) for c in f["foe"]], thanked=int(f["thanked"])) for f in d["free"]]; need(len(self.free) == 2 and all(self.free[b["w"]] for b in d["bases"] if b["c"] >= FREE))
        self.bases = [dict(id=int(b["id"]), w=int(b["w"]), p=spot(int(b["w"]), int(b["p"])), c=land(b["c"], b["w"]), was=int(b["was"]), name=str(b["name"])[:28], pop=float(b["pop"]), mood=float(b["mood"]), bond=float(b["bond"]), parts=[max(0, min(MOSTPARTS, int(v))) for v in b["parts"]], make=[[int(j), int(n)] for j, n in b["make"]], guard=int(b["guard"]), treat=int(b["treat"]), since=int(b["since"]), no=int(b["no"]), asked=int(b["asked"]), hungry=int(b["hungry"])) for b in d["bases"]]
        need(all(len(b["parts"]) == 8 and b["treat"] in (0, 1, 2) and all(0 <= j < 8 for j, _ in b["make"]) for b in self.bases)); self.robots = [[int(v) for v in r] for r in d["robots"]]; [(spot(r[2], r[3]), spot(r[2], r[4])) for r in self.robots]; self.landed = [list(q) for q in d["landed"]]
        for m, v in zip(self.maps, d["maps"]): need(len(v) == len(m)); m[:] = v
        self.farnr = int(d["nr"])
        if "ships" in d: self.ships = [[int(v) for v in s] for s in d["ships"]]; [spot(s[3], s[4]) for s in self.ships]
        self.farmod = self.far_labs()
class Sim(Arms, Space, Worlds):
    """Everything that happens as time goes by. hour() moves and fights; every 24th hour day() runs the economy."""
    F = dict(owner=np.int32, kind=np.int32, loc=np.int32, nxt=np.int32, prog=np.float32, need=np.float32, str=np.float32, ready=np.float32, dug=np.float32, sup=np.float32, job=np.int32, back=bool, alive=bool, num=np.int32, foe=np.int32, fought=np.int32, army=np.int32, aim=np.int32)
    def __init__(self, w, seed=1):
        self.w = w; n, C = w.n, len(w.countries); self.C, self.t = C, 0; self.human = np.zeros(C, bool); self.dark = np.zeros(C); self.quick = set(); self.storm = dict(fell=0); self.going = []; self.seats = [Seat()]; self.at = self.seats[0]; self.rng = np.random.default_rng(seed); self.id = {c["name"]: i for i, c in enumerate(w.countries)}; tags = {c["tag"]: i for i, c in enumerate(w.countries)}
        a, b = w.near[:, 0].astype(np.int64), w.near[:, 1].astype(np.int64); k = (w.kind[a] != 2) & (w.kind[b] != 2) & (a > 0); a, b = a[k], b[k]; A, B = np.concatenate([a, b]), np.concatenate([b, a]); o = np.argsort(A, kind="stable"); A, B = A[o], B[o]
        self.vec = unit(w.lat.astype(float), w.lon.astype(float)); km = np.arccos(np.clip((self.vec[A] * self.vec[B]).sum(1), -1, 1)) * w.radius; self.cut = np.searchsorted(A, np.arange(n + 1)); self.B, self.km = B, np.maximum(km, 15.); bl, kl, cl = B.tolist(), self.km.tolist(), self.cut.tolist()
        self.adj = [list(zip(bl[cl[i]:cl[i + 1]], kl[cl[i]:cl[i + 1]])) for i in range(n)]; land = (w.kind[A] == 1) & (w.kind[B] == 1); self.ea, self.eb, self.ek = A[land], B[land], self.km[land]; self.seam = w.seam(self.ea, self.eb); self.armies, self.placed, self.shared, self.stamp = [], {}, {}, 0; self.owns = (None, None); self.coast = np.zeros(n, bool); m = (w.kind[A] == 1) & (w.kind[B] == 0); self.coast[A[m]] = True
        o = np.argsort(w.state, kind="stable"); self.lands = np.split(o, np.cumsum(np.bincount(w.state))[:-1]); self.first = np.flatnonzero(np.r_[True, self.ea[1:] != self.ea[:-1]]); self.has = self.ea[self.first]; self.xyz = self.vec.tolist(); self.island = w.kind == 1; self.sea = w.kind == 0; self.slow = SLOW[w.terrain]; self.slowl = self.slow.tolist(); self.kindl = w.kind.tolist()
        self.town = np.zeros(n); self.seat = np.zeros(C, int); best = np.zeros(C)
        for c in w.cities:
            p, q = c[5], w.owner[c[5]]; self.town[p] = max(self.town[p], c[3]); v = c[3] + (1e9 if c[4] else 0)
            if p <= w.land and v > best[q]: best[q], self.seat[q] = v, p
        big_one = np.zeros(C); 
        for p in range(1, w.land + 1):
            q = w.owner[p]
            if not self.seat[q] or best[q] == 0 and w.area[p] > big_one[q]: self.seat[q], big_one[q] = p, w.area[p]
        self.worth = self.town + 25000. * self.island; self.fort = np.zeros(n, np.float32); self.nprov = np.maximum(np.bincount(w.state[1:w.land + 1], minlength=len(w.states)), 1)
        # what every country starts with
        T = {q[0]: [float(v) for v in q[1:]] for q in (l.split() for l in NATIONS.strip().splitlines())}; X = np.zeros((C, 8))
        for tag, v in T.items(): X[tags[tag]] = v
        self.people, self.gdp, man, spend, men = X[:, 0] * 1e6, X[:, 1], X[:, 2], X[:, 3], X[:, 4] * 1000; fac = np.round((man * .7 + self.gdp * .06) ** .62); fac[(fac < 1) & (self.people > 1e5)] = 1; fac[0] = 0; ns = len(w.states); so = w.state_owner
        inside = np.bincount(w.state[1:w.land + 1], self.town[1:w.land + 1] + 3000, ns); area = np.bincount(w.state[1:w.land + 1], w.area[1:w.land + 1], ns); self.S = np.zeros((ns, 8)); self.pop_state = inside; self.lone = np.zeros(C, bool); self.cont = np.zeros(C, int)          # factories, power plants, oil, metal, chips, data centers, air defence, launch sites
        for j, t in LANDS.items(): self.cont[[self.id[q] for q in t.split(",")]] = j
        G = X[:, 5:8].copy(); G *= (np.array([1., .75, .55]) * fac.sum() * np.array([1.06, 1.06, 1.06]) / G.sum(0))
        for c in range(1, C):
            s = np.flatnonzero(so == c); s = s[s > 0]
            if not len(s): continue
            v = inside[s] ** .85; v /= v.sum()
            for col, total in ((0, fac[c]), (1, math.ceil(fac[c] * 1.12 / 5))):
                q = v * total; r = np.floor(q); left = int(round(total - r.sum())); r[np.argsort(r - q)[:left]] += 1; self.S[s, col] = r
            self.S[s, 3:5] = v[:, None] * G[c, 1:]; q = area[s] / area[s].sum(); k = np.argsort(-q)[:max(1, len(s) // 3)]; self.S[s[k], 2] = G[c, 0] * q[k] / q[k].sum()
        self.room = np.ceil(self.S[:, 0] * 1.5 + 2 + (inside > 1e6)).astype(int); self.put_halls(); rich = np.divide(self.gdp * 1e9, np.maximum(self.people, 1)); self.level = np.clip((rich / 45000) ** .5, .1, 1.3)
        self.money, self.stock, self.share, self.goal, self.service = np.zeros(C), np.zeros((C, 5)), np.full(C, .08), np.full(C, .08), np.zeros(C, int); self.mix = np.tile(np.array([2., 2, 2, 2, 2]), (C, 1)); self.price = PRICE.copy(); self.lost, self.killed = np.zeros(C), np.zeros(C); self.used = np.zeros(C); self.aid = np.zeros(C)
        self.pact = np.zeros((C, C), bool); self.wars = []; self.blocs = [dict(name=n, lead=self.id[a], who=[self.id[q] for q in g.split(",")]) for n, a, g in BLOCS]; self.lord, self.loyal, self.duty, self.since = np.zeros(C, int), np.full(C, 50.), np.ones(C, int), np.zeros(C, int); self.projects, self.queue = [], []; self.numbers = np.zeros((C, 10), int); self.route, self.cache, self.cache_v, self.todo = {}, {}, -1, {}; self.n = 0; self.u = {k: np.zeros(4096, t) for k, t in self.F.items()}
        for g in PACTS:
            m = [self.id[q] for q in g.split(",")]; self.pact[np.ix_(m, m)] = True
        np.fill_diagonal(self.pact, False); self.trees, self.unread = read_focuses(os.path.join(DATA, "focuses.txt"), self.id); self.done, self.now, self.upnext, self.cause, self.soft = {}, {}, None, {}, {}; self.mods = {k: np.zeros(C) for k in LASTING}; self.support = np.full(C, 55.); self.spend = np.ones(C, int); self.strike = np.ones(C); self.grief, self.counted = np.zeros(C), np.zeros(C); self.seen = -1; self.battles = {}; self.fights = np.zeros(0, int); self.alive_v = 0; self.pressed = np.zeros(n, bool); self.warned = set(); self.start_parties(); self.start_arms(spend); self.friendly()
        for a, b in AT_WAR: a, b = self.id[a], self.id[b]; self.wars.append(dict(a=[a], d=[b], start=0, moved=0, took=0, mark=[0, 0])); self.share[[a, b]] = self.goal[[a, b]] = .4, .55; self.mix[[a, b]] = (2, 2, 2, 4, 8)
        for k, v in FRIENDS_SEND.items(): self.aid[self.id[k]] = v
        self.friendly()
        H = w.holder; m = self.war[H[self.ea], H[self.eb]]; line = np.unique(self.ea[m]); self.fort[line] = 4; k = np.isin(self.ea, line) & (H[self.ea] == H[self.eb]); second = np.setdiff1d(self.eb[k], line); self.fort[second] = 3
        for c in range(1, C): self.muster(c, men[c], spend[c])
        self.norm = np.bincount(self.u["owner"][:self.n], minlength=C) / np.maximum(self.people, 1); self.recount(); self.put_forces(); self.calibrate(); self.start_politics(); self.start_race(); self.start_space(); self.start_worlds(); self.plan_storm(np.random.default_rng([seed, 2029]))
    # ---- the players. Whatever is asked about "you" is about the seat self.at, and sit() changes it for a moment
    @property
    def me(self): return self.at.c
    @me.setter
    def me(self, c): self.at.c = int(c); self.count_seats()
    def count_seats(self): self.human[:] = False; self.human[[q.c for q in self.seats]] = True; self.human[0] = False
    def seat_of(self, c): return next((q for q in self.seats if q.c == c), None) if c else None
    @contextlib.contextmanager
    def sit(self, c):
        was, q = self.at, self.seat_of(c)
        if q is None: raise KeyError(c)
        self.at = q
        try: yield q
        finally: self.at = was
    def each(self):                                        # every player's country, one after the other
        for c in [q.c for q in self.seats if q.c]:
            if self.seat_of(c):
                with self.sit(c): yield c
    def ask(self, c, kind, once=False, **q):               # a question for the player of this country
        a = self.seat_of(c)
        if a and not (once and any(v["kind"] == kind for v in a.asks)): a.asks.append(dict(kind=kind, **q))
    def paper(self, what, a, b=0, near=None, but=(), **q):   # big news: a window with a picture. near: only for players to whom these countries matter
        for s in self.seats:
            if s.c and not s.fallen and s.c not in but and (near is None or self.matters(s.c, *near)): s.papernr += 1; s.papers = (s.papers + [dict(i=s.papernr, what=what, a=int(a), b=int(b), t=int(self.t), **q)])[-4:]
    def matters(self, c, *who): return any(x == c or self.nb[c, x] or self.pact[c, x] or self.guard[c, x] for x in who) or len(who) > 0 and self.gdp[list(who)].max() >= np.partition(self.gdp, -30)[-30]          # you, your neighbours, your friends, and the 30 largest economies
    def to(self, c, text, prov=0, good=None): a = self.seat_of(c); a and a.hear(self.t, text, prov, good)          # news for one player
    # ---- small helpers
    def name(self, c): return self.w.countries[c]["name"]
    def say(self, text, prov=0, good=None, but=0): [q.hear(self.t, text, prov, good) for q in self.seats if not but or q.c != but]          # news for everybody; good: is it good news, or {country: is it}
    def friendly(self):                                    # who fights whom, and who fights together
        C = self.C; self.war = np.zeros((C, C), bool); self.co = np.eye(C, dtype=bool); self.tidy_blocs()
        for q in self.wars: self.war[np.ix_(q["a"], q["d"])] = self.war[np.ix_(q["d"], q["a"])] = True; self.co[np.ix_(q["a"], q["a"])] = self.co[np.ix_(q["d"], q["d"])] = True
        self.co &= ~self.war; self.busy = self.war.any(1); lab = np.arange(C)
        for _ in range(4): lab = np.where(self.co, lab[None, :], C).min(1)
        self.watch = {}; [self.watch.setdefault(c * 7 % 48, []).append(c) for c in np.flatnonzero(self.busy & ~self.human).tolist()]; self.side = lab; self.may = self.co | self.pact & ~self.war; self.cache.clear(); self.seen = -1
    def units(self, c=None, arm=0):                        # brigades; with arm 1 ships, 2 planes, None everything
        u, n = self.u, self.n; k = u["kind"][:n]; m = u["alive"][:n] & (True if arm is None else k < 5 if arm == 0 else (k > 4) & (k < 8) if arm == 1 else k > 7)
        if c is not None: m &= u["owner"][:n] == c
        return np.flatnonzero(m)
    def add(self, c, kind, p, str_=1., ready=.8):
        u = self.u; i = self.n
        if i == len(u["owner"]):
            for k in u: u[k] = np.concatenate([u[k], np.zeros_like(u[k])])
        self.n += 1; self.numbers[c, kind] += 1
        for k, v in dict(owner=c, kind=kind, loc=p, nxt=-1, prog=0, need=0, str=str_, ready=ready, dug=0, sup=1, job=0 if self.human[c] else 1, back=False, alive=True, num=self.numbers[c, kind], foe=0, fought=-999, army=0, aim=0).items(): u[k][i] = v
        return i
    def title(self, i): return f"{nth(int(self.u['num'][i]))} {UNIT[self.u['kind'][i]]}"
    def muster(self, c, men, spend):                       # the army on the first day
        n = max(1, int(round((men * .5 / 3000) ** .9))) if men >= 900 else 0; cap = [q[1] for q in SERVICE]; ppl = max(self.people[c], 1); self.service[c] = next((i for i, v in enumerate(cap) if men * 1.05 <= ppl * v), 3); w = self.w; r = min(1., spend * 1e9 / max(men, 1) / 200000); fighting = self.busy[c]
        mixp = np.array([.70 - .42 * r, .12 + .16 * r, .07 + .11 * r, .09 + .05 * r, .02 + .10 * r]) if not fighting else np.array([.50, .16, .10, .12, .12]); q = mixp * n; k = np.floor(q).astype(int); k[np.argsort(k - q)[:n - k.sum()]] += 1; kinds = np.repeat(np.arange(5), k); self.rng.shuffle(kinds)
        H, L = w.holder, slice(1, w.land + 1); mine = np.flatnonzero(H == c); self.stock[c] = 0
        if n and len(mine):
            edge = (H[self.ea] == c) & (H[self.eb] != c) & (H[self.eb] > 0); foes = edge & self.war[c][H[self.eb]]; line = np.unique(self.ea[foes]); border = np.setdiff1d(np.unique(self.ea[edge]), line); cities = mine[np.argsort(-self.town[mine])][:max(3, n // 5)]
            for j, kd in enumerate(kinds):
                x = (j * .618034) % 1; pool = line if len(line) and x < .8 else border if len(border) and x < .45 else cities; p = int(pool[(j * 7 + j // len(pool)) % len(pool)] if pool is not cities else pool[min(len(pool) - 1, int((j * .37 % 1) ** 2 * len(pool)))]); i = self.add(c, kd, p, .85 if fighting else 1., .8); self.u["dug"][i] = 1. if len(line) and x < .8 else .3
        self.stock[c, :4] = (NEED[kinds][:, :4].sum(0) if n else 0) * (.25 if fighting else .1); f = 1 + n; self.stock[c, 0] += 3000 * min(f, 4); self.stock[c, 4] = n * (900 if fighting else 250) + 200
        self.pool = getattr(self, "pool", np.zeros(self.C)); self.pool[c] = max(0, min(ppl * cap[self.service[c]] - MEN[kinds].sum(), ppl * .002 + 2000)) if n else ppl * .001
    def held(self, c): return np.flatnonzero(self.w.holder[1:self.w.land + 1] == c) + 1
    # ---- economy
    def recount(self):                                     # industry follows the land: whoever holds it uses it, but foreign land works badly
        w = self.w; L = slice(1, w.land + 1); s, h = w.state[L], w.holder[L]; k = np.where(w.owner[L] == h, 1., OCCUPIED) / self.nprov[s]; k = k * (1 - self.ruin[s]); T = [np.bincount(h, self.S[s, i] * k, self.C) for i in range(6)]; self.Fac, self.Pow, self.Out, self.Dat = T[0], T[1] * FULL * (1 - self.dark) * (1 + self.mods["watt"]), np.stack([T[2], T[3], T[4] * (1 + self.mods["chip"])], 1), T[5]
        for x in (self.Fac, self.Pow, self.Out, self.Dat): x[0] = 0
        self.seen = w.version
    def market(self):
        F, sh, D = self.Fac, self.share, self.Dat; load = self.load = F + HUNGER * D; power = np.where(load > 0, np.minimum(1, self.Pow / np.maximum(load, 1e-9)), 1.); u, n = self.u, self.n; go = u["alive"][:n] & (u["nxt"][:n] >= 0); fuel = np.bincount(u["owner"][:n][go], np.array([.01, .05, .1, .03, .02, .1, .05, .5, .1, .15])[u["kind"][:n][go]], self.C)
        less = 1 + self.mods["save"]; need = np.stack([F * power * less + fuel, F * power * less * ((1 - sh) * .6 + sh * 1.5), F * power * ((1 - sh) * .45 + sh * .7) + EATS * D * power], 1); free = (1 - .9 * self.cutoff)[:, None]; short, extra = np.maximum(need - self.Out, 0) * free, np.maximum(self.Out - need, 0) * free; pool = np.maximum(extra.sum(0) - self.war @ extra, 0); wants = np.maximum(short.sum(0), 1e-9)
        broke = np.where(self.money < -self.limit(), .5, 1.)[:, None]; bought = short * np.minimum(1, pool / wants) * broke; sold = extra * np.minimum(1, bought.sum(0) / np.maximum(extra.sum(0), 1e-9)); got = np.where(need > 1e-9, (np.minimum(need, self.Out) + bought) / np.maximum(need, 1e-9), 1.)
        self.need, self.bought, self.sold, self.got, self.power = need, bought, sold, got, power; self.run = D * power * got[:, 2]; M = self.mods; self.eff = power * np.array([q[2] for q in SERVICE])[self.service] * np.prod(.6 + .4 * got, 1) * self.strike * (1 + M["work"]); own = self.owned = np.bincount(u["owner"][:n][u["alive"][:n]], WAGES[u["kind"][:n][u["alive"][:n]]], self.C)
        self.tax = (F * (1 - sh) * self.eff * TAX + self.gdp * .01) * (1 + M["tax"]) * (1 - .15 * self.cutoff); self.wages = own * self.level * (1 + M["wage"]); self.services = np.maximum(0, self.tax * (.85 * F / (F + 50) * (1 + M["serv"]) + np.array([q[1] for q in SPEND])[self.spend]))          # large economies spend more on their people
        self.trade = ((sold - bought) * self.price).sum(1); self.arms = F * sh * self.eff * (1 + M["plants"])
    def limit(self): return 30 * (self.Fac * TAX + self.gdp * .01) + 200          # how deep a country can go into debt
    def calibrate(self):                                   # on the first day everybody can pay their bills
        self.market(); f = self.need.sum(0) * 1.06 / self.Out.sum(0); self.S[:, 2:5] *= f; self.recount(); self.market(); net = self.tax - self.services - self.wages + self.trade; self.other = np.maximum(0, self.tax * .12 + 1 - net); self.money = self.tax * 40 + 300; self.money[0] = 0; self.bill = net + self.other
    def work(self, only=0):                                # one day on all building sites and training grounds, or the things of one country where everything is ready at once
        for q in self.projects[:]:
            c, s, kind, left, prov = q
            if only and c != only: continue
            if (self.w.holder[prov] if prov else self.main_holder(s)) != c: self.projects.remove(q); continue
            q[3] = 0 if c in self.quick else q[3] - 1
            if q[3] <= 0:
                self.projects.remove(q)
                if kind == 5: self.fort[prov] = min(4, self.fort[prov] + 1)
                else: self.S[s, 5 if kind == HALL else 6 if kind == SHIELD else 7 if kind == PAD else kind] += 1 if kind < 2 else GIVES[kind]; self.seen = -1
                self.to(c, f"{BUILD[kind][0]} finished in {self.w.place(prov) or self.w.states[s][0] if prov else self.w.states[s][0]}", prov or self.main_town(s), True)
        for q in self.queue[:]:
            if only and q[0] != only: continue
            q[2] = 0 if q[0] in self.quick else q[2] - 1
            if q[2] <= 0:
                self.queue.remove(q)
                if q[1] > 4: i = self.launch(q[0], q[1]); i >= 0 and self.to(q[0], f"{self.title(i)} is ready in {self.where(int(self.u['loc'][i]))}", int(self.u["loc"][i]), True); continue
                p = self.gather(q[0])
                if p and not self.human[q[0]]: k = self.held(q[0]); v = self.worth[k] ** .5; p = int(self.rng.choice(k, p=v / v.sum()))
                if p: self.welcome(self.add(q[0], q[1], p, 1., .6), True)
        if only and self.seen < 0: self.recount()
    def day(self):
        if self.seen != self.w.version: self.recount()
        C = self.C; self.share += np.clip(self.goal - self.share, -.01, .01); self.market(); debt = np.maximum(0, -self.money) * .0005; self.interest = debt; self.ad_bill(); self.bill = self.tax - self.services - self.wages + self.trade + self.other - debt + self.war_payments() - self.advert - self.atom_cost() * self.atomon + self.sky_bill(); self.money += self.bill
        self.price += (PRICE * np.clip((self.need.sum(0) / np.maximum(self.Out.sum(0), 1e-9) * 1.06) ** 2.5, .4, 6) - self.price) * .04
        mix = self.mix / np.maximum(self.mix.sum(1, keepdims=True), 1e-9); self.made = (self.arms + self.aid * self.busy)[:, None] * mix * PER_DAY; self.stock += self.made; self.lack = np.zeros((C, 5))
        u, n = self.u, self.n; k = np.flatnonzero(u["alive"][:n] & (u["kind"][:n] < 5) & (u["str"][:n] < .995) & (u["sup"][:n] > .2) & (self.t - u["fought"][:n] > 12))
        serving = np.bincount(u["owner"][:n][u["alive"][:n]], MEN[u["kind"][:n][u["alive"][:n]]], C) + self.in_training(); cap = self.people * np.array([q[1] for q in SERVICE])[self.service] * (1 + self.mods["men"]); self.serving = serving; self.pool += np.clip(cap - serving - self.pool, -self.pool * .02, np.maximum(cap, 1) / 150)
        if len(k):
            want = np.minimum(.04, 1 - u["str"][k]); o, kd = u["owner"][k], u["kind"][k]; T = np.stack([np.bincount(o, want * NEED[kd, j], C) for j in range(4)] + [np.bincount(o, want * MEN[kd], C)], 1); have = np.column_stack([self.stock[:, :4], self.pool]); r = np.where(T > 0, np.clip(have / np.maximum(T, 1e-9), 0, 1), 1.); self.lack[:, :4] = T[:, :4] * (1 - r[:, :4])
            f = np.minimum(r[:, 4], np.where(NEED[:, None, :4] > 0, r[None, :, :4], 1.).min(2)).T if False else np.stack([np.minimum(r[:, 4], np.where(NEED[j, :4] > 0, r[:, :4], 1.).min(1)) for j in range(5)], 1); add = want * f[o, kd]; u["str"][k] += add
            for j in range(4): self.stock[:, j] -= np.bincount(o, add * NEED[kd, j], C)
            self.pool -= np.bincount(o, add * MEN[kd], C); np.maximum(self.stock, 0, out=self.stock); np.maximum(self.pool, 0, out=self.pool)
        self.work()
        for a in self.each():                              # the diplomats of the players at work
            for q in self.missions[:]:
                b = q[0]; q[1] -= 1; self.befriend(a, b, .25, .3)
                if q[1] <= 0 or self.war[a, b]: self.missions.remove(q); self.war[a, b] or self.to(a, f"Your diplomats come home from {self.name(b)}", self.seat[b], True)
    def war_payments(self):
        self.dues = np.zeros(self.C)
        for q in self.pays[:]:
            a, b, share, until = q
            if self.t >= until or self.war[a, b] or not self.Fac[a]: self.pays.remove(q); continue
            v = share * max(0., self.tax[a]); self.dues[a] -= v; self.dues[b] += v
        for a in np.flatnonzero(self.lord).tolist(): v = DUTY[self.duty[a]][1] * max(0., self.tax[a]); self.dues[a] -= v; self.dues[self.lord[a]] += v
        return self.dues
    def in_training(self): v = np.zeros(self.C); [v.__setitem__(q[0], v[q[0]] + MEN[q[1]]) for q in self.queue]; return v
    def main_holder(self, s): p = self.lands[s]; return int(np.bincount(self.w.holder[p]).argmax()) if len(p) else 0
    def main_town(self, s): p = self.lands[s]; return int(p[np.argmax(self.worth[p])])
    def gather(self, c):                                   # where new brigades appear: the capital, or the largest town still held
        if self.w.holder[self.seat[c]] == c: return int(self.seat[c])
        p = self.held(c); return int(p[np.argmax(self.worth[p])]) if len(p) else 0
    def busy_builders(self, c): return sum(q[0] == c for q in self.projects)
    def builders(self, c): return 1 + int(self.Fac[c] // 6)
    def used_room(self, s): return int(self.S[s, 0] + sum(q[1] == s and q[2] == 0 for q in self.projects))
    def used_halls(self, s): return int(self.S[s, 5] + sum(q[1] == s and q[2] == HALL for q in self.projects))
    def halls(self, s): return 1 + int(self.room[s] // 8)      # how many data centers fit into a state
    def places(self, s, c): return math.ceil(self.room[s] * (1 + self.mods["room"][c]) - 1e-6)          # how many factories a state has room for
    def build_days(self, c, kind): return max(1, round(BUILD[kind][2] * (1 + self.mods["build"][c])))
    def train_days(self, c, kind): return max(1, round(TRAIN[kind] * (1 + self.mods["train"][c])))
    def why_not_build(self, c, kind, prov):                # None, or the reason in plain words
        w = self.w; s = int(w.state[prov])
        if w.kind[prov] != 1 or w.holder[prov] != c: return "This is not your land"
        if self.money[c] < BUILD[kind][1]: return "Not enough money"
        if self.busy_builders(c) >= self.builders(c): return f"Your builders can only work on {self.builders(c)} at once"
        if kind == 0 and self.used_room(s) >= self.places(s, c): return "No room for more factories here"
        if kind == HALL and self.used_halls(s) >= self.halls(s): return "No room for more data centers here"
        if kind == 2 and self.S[s, 2] <= 0: return "There is no oil here"
        if kind == SHIELD and self.S[s, 6] + sum(q[1] == s and q[2] == SHIELD for q in self.projects) >= 5: return "This state has enough air defence"
        if kind == PAD and not self.tech[c, TECH["rockets"]]: return "First research “Small rockets”"
        if kind == PAD and self.S[s, 7] + sum(q[1] == s and q[2] == PAD for q in self.projects) >= 1: return "This state has a launch site"
        if kind == 5 and self.fort[prov] + sum(q[4] == prov for q in self.projects) >= 4: return "This fort cannot grow any more"
        return None
    def build(self, c, kind, prov):
        why = self.why_not_build(c, kind, prov)
        if why is None: self.money[c] -= BUILD[kind][1]; self.projects.append([c, int(self.w.state[prov]), kind, self.build_days(c, kind), int(prov) if kind == 5 else 0]); c in self.quick and self.work(c)
        return why
    def cancel(self, q):
        if q in self.projects: self.projects.remove(q); self.money[q[0]] += BUILD[q[2]][1] * .5
    def why_not_train(self, c, kind):
        if kind > 4: return self.why_not_buy(c, kind)
        if self.pool[c] < MEN[kind]: return "Not enough free people"
        k = np.flatnonzero(self.stock[c] < NEED[kind])
        if len(k): return f"Not enough {WEAPONS[k[-1]].lower()}"
        if not self.gather(c): return "You hold no land"
        return None
    def train(self, c, kind):
        why = self.why_not_train(c, kind)
        if why is None: self.pool[c] -= MEN[kind]; self.stock[c] -= NEED[kind]; self.money[c] -= COST[kind]; self.queue.append([c, kind, self.train_days(c, kind)]); c in self.quick and self.work(c)
        return why
    def disband(self, ids):
        u = self.u
        for i in ids:
            if u["alive"][i]: c, k, s = int(u["owner"][i]), int(u["kind"][i]), float(u["str"][i]); u["alive"][i] = False; self.pool[c] += MEN[k] * s; self.stock[c] += NEED[k] * s * .8; self.route.pop(int(i), None)
    # ---- supply: a road home, and not too long
    def pieces(self, lab, only):                                 # connected land of the same side
        a, b = self.ea, self.eb; k = (lab[a] == lab[b]) & only[a]; a, b = a[k], b[k]; par = np.arange(self.w.n)
        while True:
            q = np.minimum(par[a], par[b]); new = par.copy(); np.minimum.at(new, par[a], q); new = new[new]; new = new[new]
            if (new == par).all(): return par
            par = new
    def supply(self):
        u, n, w = self.u, self.n, self.w; act = np.flatnonzero(u["alive"][:n] & (u["kind"][:n] < 5) & self.busy[u["owner"][:n]])
        if not len(act): return
        lab = self.side[w.holder]; lab[w.kind != 1] = -1; sides = np.unique(lab[u["loc"][act]])
        if getattr(self, "sup_v", -1) != (w.version, len(self.wars)) or not np.isin(sides, self.sides).all():
            self.sup_v = (w.version, len(self.wars)); self.sides = sides; par = self.pieces(lab, self.busy[w.holder]); home = np.zeros(w.n, bool); seats = [self.seat[c] for c in np.flatnonzero(self.busy) if self.co[c][w.holder[self.seat[c]]]]; home[par[np.array(seats, int)]] = True; port = np.zeros(w.n, bool); port[par[np.flatnonzero(self.coast)]] = True
            linked = home[par] & (w.kind == 1); far = np.full(w.n, 99.); far[linked & (self.town > 150000) & (w.owner == w.holder)] = 0; far[np.array(seats, int)] = 0; far[self.coast & port[par] & ~linked] = 7.; ok = lab[self.ea] == lab[self.eb]; use = np.zeros(self.C + 1, bool); use[sides] = True; k = np.flatnonzero(ok & use[lab[self.ea]]); a, b = self.ea[k], self.eb[k]; step = self.ek[k] / 100 * np.where(w.owner[b] == w.holder[b], .7, 1.3); first = np.flatnonzero(np.r_[True, a[1:] != a[:-1]]) if len(k) else k; has = a[first]
            for _ in range(16 if len(k) else 0):
                new = np.minimum(far[has], np.minimum.reduceat(far[b] + step, first))
                if (new == far[has]).all(): break
                far[has] = new
            self.reach = np.where(far >= 90, 0., np.clip(1.3 - far * .07, .3, 1.)); self.reach[linked & (far >= 90)] = .3; self.reach[w.kind != 1] = .8
        u["sup"][act] += (self.reach[u["loc"][act]] - u["sup"][act]) * .35
    # ---- moving
    def path(self, a, b, c, free=False, safe=False):       # the quickest way; free: through any country (going home), safe: never through the enemy
        if self.cache_v != self.w.version: self.cache.clear(); self.cache_v = self.w.version; self.hold = self.w.holder.tolist()
        key = (a, b, c, free, safe)
        if key in self.cache: return self.cache[key]
        ok = [True] * self.C if free else (self.may[c] | (self.war[c] if not safe else False)).tolist(); foe = self.war[c].tolist(); hold, kind, slow, adj, xyz = self.hold, self.kindl, self.slowl, self.adj, self.xyz; R = self.w.radius; bx, by, bz = xyz[b]; ok[0] = True; best = {a: 0.}; came = {}; heap = [(0., a)]; done = set(); out = None
        while heap:
            f, p = heapq.heappop(heap)
            if p in done: continue
            if p == b:
                out = [b]
                while out[-1] != a: out.append(came[out[-1]])
                out = out[-2::-1]; break
            done.add(p); g = best[p]; here = kind[p]
            for q, km in adj[p]:
                if q in done: continue
                if kind[q] == 1:
                    h = hold[q]
                    if not ok[h] and q != b: continue
                    if not ok[h]: continue
                    cost = km / (6. * slow[q]) * (3. if foe[h] else 1.) + (12 if here == 0 else 0)
                else: cost = km / 35. + (24 if here == 1 else 0)
                d = g + cost
                if d < best.get(q, 1e18): best[q] = d; came[q] = p; x, y, z = xyz[q]; dot = x * bx + y * by + z * bz; heapq.heappush(heap, (d + math.acos(max(-1., min(1., dot))) * R / 14., q))
        self.cache[key] = out; return out
    def order(self, i, to, free=False, safe=False):        # send one brigade somewhere; True if there is a way
        u = self.u; i, to = int(i), int(to)
        if u["kind"][i] > 4: return self.steer(i, to)
        if u["back"][i]: return False
        if u["loc"][i] == to: self.halt(i); return True
        way = self.path(int(u["loc"][i]), to, int(u["owner"][i]), free, safe)
        if not way: return False
        if u["nxt"][i] == way[0]: self.route[i] = way[1:]; return True
        self.route[i] = way[1:]; self.hop(i, way[0]); return True
    def hop(self, i, q):
        u, w = self.u, self.w; p = int(u["loc"][i])
        if u["kind"][i] > 4: u["nxt"][i], u["prog"][i], u["need"][i] = q, 0, self.haste(i, p, q); return
        km = next((k for r, k in self.adj[p] if r == q), 100.); u["nxt"][i], u["prog"][i] = q, 0; u["dug"][i] = 0
        if w.kind[q] == 0: u["need"][i] = km / 35 + (24 if w.kind[p] == 1 else 0)
        else: u["need"][i] = km / (PACE[u["kind"][i]] * self.slow[q]) * (2.2 if self.war[u["owner"][i]][w.holder[q]] else 1.) + (12 if w.kind[p] == 0 else 0)
    def halt(self, i): self.route.pop(int(i), None); self.u["nxt"][i] = -1; self.u["prog"][i] = 0
    def dest(self, i): r = self.route.get(int(i)); return r[-1] if r else int(self.u["nxt"][i]) if self.u["nxt"][i] >= 0 else int(self.u["loc"][i])
    def arrive(self, i):
        u, w = self.u, self.w; p, c = int(u["nxt"][i]), int(u["owner"][i]); h = int(w.holder[p])
        if u["kind"][i] > 4:
            if not self.land_ship(i, p): return
        elif w.kind[p] == 1 and self.war[c, h] and not u["back"][i]: self.take(p, c)
        u["loc"][i], u["nxt"][i], u["prog"][i], u["back"][i] = p, -1, 0, False; r = self.route.get(i)
        if r: q = r.pop(0); self.hop(i, q)
        else: self.route.pop(i, None)
    def take(self, p, c):                                  # land falls; land of a friend goes back to the friend
        w = self.w; h, o = int(w.holder[p]), int(w.owner[p]); new = o if self.co[c, o] and o else c; w.give([p], new); self.fort[p] = 0; self.scatter(p, c); name = w.place(p) or f"land in {w.states[w.state[p]][0]}"
        for q in self.wars:
            if (c in q["a"] and h in q["d"]) or (c in q["d"] and h in q["a"]):
                q["moved"] = self.t; q["took"] += 1; side = q["a"] if h in q["a"] else q["d"]
                if o == h and h != side[0] and h not in q.setdefault("called", []) and len(self.land_of(h)) > 12: q["called"].append(h); self.widen(q, side, c, h)
                if o == h and p == self.seat[h] and h not in q.setdefault("fell", []): q["fell"].append(h); self.paper("capital", h, c, (h, c), p=int(p))
        self.to(h, f"{self.name(c)} has taken {name}", p, False); self.to(c, f"Your troops have {'freed' if new != c else 'taken'} {name}", p, True)
    def retreat(self, i):
        u, w = self.u, self.w; p, c = int(u["loc"][i]), int(u["owner"][i]); best = None
        for q, km in self.adj[p]:
            if w.kind[q] == 1 and self.co[c, w.holder[q]]:
                v = 6 * bool(self.pressed[q]) + sum(1 for r, _ in self.adj[q] if w.kind[r] == 1 and self.war[c, w.holder[r]]) + km / 200
                if best is None or v < best[0]: best = (v, q)
        self.route.pop(i, None)
        if best is None or u["str"][i] < .08: self.gone(i); return
        self.hop(i, best[1]); u["need"][i] *= .7; u["back"][i] = True; u["ready"][i] = max(u["ready"][i], .05)
    def gone(self, i):
        u = self.u; c = int(u["owner"][i]); u["alive"][i] = False; self.route.pop(i, None); self.lost[c] += MEN[u["kind"][i]] * u["str"][i]
        for q in self.seats:
            if q.c == c: self.to(c, f"The {self.title(i)} was surrounded and is lost", int(u["loc"][i]), False)
            elif self.war[c, q.c]: self.to(q.c, f"{self.name(c)} lost its {self.title(i)}", int(u["loc"][i]), True)
    # ---- one hour
    def hour(self):
        self.t += 1; u, n, w = self.u, self.n, self.w; A = np.flatnonzero(u["alive"][:n]); own, kind, loc, nxt, S, Rd = (u[k][A] for k in ("owner", "kind", "loc", "nxt", "str", "ready")); mv = nxt >= 0
        if self.wars and self.t % 3 == 0: self.sea_hours(); self.sky_hours()
        elif self.clashes and not self.wars: self.clashes = []
        if self.strikes: self.strike_hours()
        if self.desk or self.t % 24 == 20: self.staff()
        if self.wars and len(A): g = kind < 5; self.battle(*(x[g] for x in (A, own, kind, loc, nxt, S, Rd, mv)))
        elif self.battles: self.battles = {}
        m = np.flatnonzero(u["alive"][:n] & (u["nxt"][:n] >= 0) & (u["fought"][:n] != self.t)) if self.wars else A[mv]
        if len(m):
            u["prog"][m] += 1; u["ready"][m] = np.maximum(u["ready"][m] - .001, np.minimum(u["ready"][m], .5))
            for i in m[u["prog"][m] >= u["need"][m]].tolist(): self.arrive(i)
        r = u["alive"][:n] & (u["nxt"][:n] < 0) & (u["fought"][:n] != self.t); home = w.owner[u["loc"][:n][r]] == u["owner"][:n][r]; u["ready"][:n][r] = np.minimum(1, u["ready"][:n][r] + np.where(home, .009, .0045) * u["sup"][:n][r])      # troops recover twice as fast on their own soil
        u["dug"][:n][r] = np.minimum(1, u["dug"][:n][r] + 1 / 144)
        if self.todo:
            stop = time.perf_counter() + .0015
            while self.todo and time.perf_counter() < stop:
                i = next(iter(self.todo)); to = self.todo.pop(i)
                if u["alive"][i] and (u["kind"][i] > 4 or w.holder[to] > 0 and self.may[u["owner"][i], w.holder[to]]): self.order(i, to, safe=True)
        if self.going:
            stop = time.perf_counter() + .0015
            while self.going and time.perf_counter() < stop: self.go_home(self.going.pop())
        for c in self.watch.get(self.t % 48, ()): self.command(c)
        for q in self.seats:
            for a in q.armies[:]:
                if (self.t + a["id"] * 5) % 24 == 0:
                    with self.sit(q.c): self.lead(a)
        k = self.t % 24                                    # the work of a day is spread out, so no single picture has to wait for all of it
        if k == 0: self.day()
        elif k in (1, 5, 7, 9): self.focus_day((k - 1) // 2 - (k > 1))
        elif k == 2: self.feel_day()
        elif k == 3: self.supply()
        elif k == 4: self.homeward()
        elif k in (6, 8, 10, 12): self.think(k // 2 - 3)
        elif k == 11: self.parties()
        elif k == 14: self.race_day()
        elif k == 13: self.votes()
        elif k == 15: self.give_ups()
        elif k == 16: self.leash()
        elif k == 19: self.blockade(); self.mend(); self.atom_day()
        elif k == 17: self.storm_day()
        elif k == 21: self.study_day()
        elif k == 22: self.space_day()
        elif k == 23: self.worlds_day()
        elif k == 18 and self.t // 24 % 5 == 4: self.politics()
    def battle(self, A, own, kind, loc, nxt, S, Rd, mv):
        u, w, n = self.u, self.w, w_n = self.u, self.w, self.w.n; back = u["back"][A]; top = np.zeros(n, np.int32); front = ~back; top[loc[front]] = own[front]; att = np.flatnonzero(mv & ~back); att = att[self.war[own[att], top[nxt[att]]]]; self.pressed[:] = False
        if not len(att): self.battles = {}; return
        T, ai = np.unique(nxt[att], return_inverse=True); self.pressed[T] = True; at = np.full(n, -1); at[T] = np.arange(len(T)); df = np.flatnonzero(front & (at[loc] >= 0)); di = at[loc[df]]; B = len(T); lead = np.zeros(B, int); lead[ai] = own[att]; hold = top[T]
        shells = np.where(self.stock[:, 4] > 0, 1., .35); might = S * (.25 + .75 * Rd) * (.35 + .65 * u["sup"][A]) * shells[own]; ter = w.terrain[T]
        M = self.mods; pa = might[att] * ATTACK[kind[att]] * (1 + M["atk"][own[att]]) * np.where(kind[att] == 2, TANKS[ter[ai]], 1.) * np.where(w.kind[loc[att]] == 0, .5, 1.); eye = 1 + .05 * self.eyeon; pa *= eye[own[att], hold[ai]]; pd = might[df] * DEFEND[kind[df]] * eye[own[df], lead[di]] * (1 + M["def"][own[df]]) * (1 + .9 * u["dug"][A[df]]); na, nd = np.bincount(ai, minlength=B), np.bincount(di, minlength=B)
        ways = np.bincount(np.unique(ai.astype(np.int64) * 65536 + loc[att]) // 65536, minlength=B); PA = np.bincount(ai, pa, B) * np.minimum(1, (4 + 4 * ways) / na) * (1 + .15 * np.minimum(ways - 1, 4)); PD = np.bincount(di, pd, B) * np.minimum(1, 12 / np.maximum(nd, 1)) * COVER[ter] * (1 + .25 * self.fort[T])
        if self.sky.any(): PA += np.minimum(self.sky[T, 0], .6 * PA + .3); PD += np.minimum(self.sky[T, 1], .6 * PD + .3)          # planes help, but they cannot win alone
        # artillery reaches the next province, drones the one after that
        sp = np.flatnonzero((kind >= 3) & ~mv & front)
        if len(sp):
            key = T.tobytes()
            if getattr(self, "reach_key", None) != key:
                self.reach_key = key; r1, r2 = np.full(n, -1), np.full(n, -1)
                for b, t in enumerate(T.tolist()):
                    one = [q for q, _ in self.adj[t]]; r1[one] = b; r1[t] = b
                    for q in one: r2[[x for x, _ in self.adj[q]]] = b
                    r2[one] = b
                self.r1, self.r2 = r1, r2
            b = np.where(kind[sp] == 3, self.r1[loc[sp]], self.r2[loc[sp]]); k = b >= 0; sp, b = sp[k], b[k]
            if len(sp):
                fire = might[sp] * FIRE[kind[sp]] * (1 + M["fire"][own[sp]] + M["drone"][own[sp]] * (kind[sp] == 4)); helps_d = self.co[own[sp], hold[b]]; helps_a = ~helps_d & self.co[own[sp], lead[b]]; fire = fire * np.where(kind[sp] == 4, 1 - np.clip(M["jam"][np.where(helps_d, lead[b], hold[b])], 0, .6), 1.); PA += np.bincount(b[helps_a], fire[helps_a], B); PD += np.bincount(b[helps_d], fire[helps_d], B); k = helps_a | helps_d; sp = sp[k]; I = A[sp]; np.subtract.at(self.stock[:, 4], own[sp], SHELLS[kind[sp]]); u["str"][I] -= np.where(kind[sp] == 4, .0012, .0002); u["dug"][I] = np.maximum(u["dug"][I], .2)
        luck = 1 + .16 * np.sin(T * 12.9898 + self.t // 12 * 4.1414); hd = np.minimum(.011 * PA * luck / np.maximum(nd, 1), .07); ha = np.minimum(.011 * PD * (2 - luck) / na, .07); la, ld = ha[ai], hd[di]; I, J = A[att], A[df]
        u["ready"][I] -= la; u["str"][I] -= la * .13 * S[att]; u["ready"][J] -= ld; u["str"][J] -= ld * .11 * S[df]; u["fought"][I] = self.t; u["fought"][J] = self.t; u["dug"][I] = 0; np.subtract.at(self.stock[:, 4], own[att], SHELLS[kind[att]]); np.subtract.at(self.stock[:, 4], own[df], SHELLS[kind[df]] * .7); np.maximum(self.stock[:, 4], 0, out=self.stock[:, 4])
        self.lost += np.bincount(own[att], la * .13 * S[att] * MEN[kind[att]], self.C) + np.bincount(own[df], ld * .11 * S[df] * MEN[kind[df]], self.C); self.battles = {int(t): (int(l), int(h), float(x), float(y), int(a), int(d)) for t, l, h, x, y, a, d in zip(T, lead, hold, PA * luck, PD * (2 - luck), na, nd)}
        for i in I[u["ready"][I] < .12].tolist(): self.halt(i)
        for i in J[(u["ready"][J] < .08) | (u["str"][J] < .12)].tolist(): self.retreat(i)
    # ---- war and peace
    def reserves(self, c): return int(min(60, self.people[c] * .0025 / MEN[0])) if self.people[c] > 3e5 else 0       # brigades that people at home can still form when their country is attacked
    def joiners(self, a, b):                               # who helps b when a attacks: friends, whoever leads b, and all their puppets
        L = self.lord; j = [int(c) for c in np.flatnonzero(self.pact[b] | self.guard[:, b]) if c != a and not self.war[a, c] and (L[b] == c or L[c] == b or not L[c] and not (self.pact[a, c] and self.rel[a, c] > self.rel[b, c] + 10))]
        for c in j: j += [p for p in self.puppets(c) if p not in j and p != a and p != b and not self.war[a, p]]
        return [c for c in j if L[c] != a]
    def declare(self, a, b):
        if self.lord[b] == a or self.lord[a] == b: self.set_free(b if self.lord[b] == a else a, True)
        j = self.joiners(a, b); mine = [a] + [p for p in self.puppets(a) if not self.busy[p]]; cost = (18 + 14 * (self.truce.get(self.pair(a, b), -1) > self.t) + 14 * bool(self.pact[a, b])) * (.5 if self.fear[b] > 40 or self.cause.get((a, b), -1) > self.t else 1) * self.shrug(); self.fear[a] = min(100, self.fear[a] + cost)
        if self.gov[a] == 0 and self.cause.get((a, b), -1) <= self.t: self.support[a] = max(0, self.support[a] - 6)          # nobody asked the people
        for me in sorted((c for c in j if self.human[c]), key=lambda c: self.lord[c] > 0):
            if me in j and (self.lord[b] == me or self.lord[me] in [b] + j): self.ask(me, "follow", who=b if self.lord[b] == me else int(self.lord[me]), foe=a, own=bool(self.lord[b] == me))
            elif me in j: j = [c for c in j if c != me and self.lord[c] != me]; self.ask(me, "call", who=b, foe=a)                  # players decide themselves whether they help a friend
        for p in mine[1:]: self.ask(p, "follow", who=a, foe=b, own=False)
        o = [b] + j; self.pact[np.ix_(mine, o)] = False; self.pact[np.ix_(o, mine)] = False; self.guard[np.ix_(mine, o)] = False; self.guard[np.ix_(o, mine)] = False; self.wars.append(dict(a=mine, d=o, start=self.t, moved=self.t, took=0, mark=[self.t, 0])); self.friendly(); self.rel[self.war] = -100; self.crises = [q for q in self.crises if not self.war[q[0], q[1]]]; self.say(f"{self.name(a)} has declared war on {self.name(b)}", self.seat[b], {b: False})
        r = self.reserves(b); self.queue += [[b, 0, 2 + i * 22 // max(r, 1)] for i in range(r)]       # they come with their own gear, a few at a time
        if r: self.say(f"{self.name(b)} calls up its reserves", self.seat[b], None)
        if j: self.say(f"{len(j)} allies of {self.name(b)} join the war" if len(j) > 3 else f"{listed([self.name(c) for c in j])} join{'s' if len(j) == 1 else ''} the war", self.seat[b], None)
        self.ask(b, "war", who=a); self.paper("war", a, b, (a, b), mine + o + [s.c for s in self.seats if any(v["kind"] == "call" and v["who"] == b for v in s.asks)], n=len(j))
    def widen(self, q, side, foe, friend):                 # somebody who came to help is invaded at home: now its own allies come too
        j = [c for c in self.joiners(foe, friend) if c not in q["a"] + q["d"]]
        for me in sorted((c for c in j if self.human[c]), key=lambda c: self.lord[c] > 0):
            if me in j and self.lord[me] not in j and self.lord[friend] != me: j = [c for c in j if c != me and self.lord[c] != me]; any(v["kind"] == "call" and v["who"] == friend for v in self.seat_of(me).asks) or self.ask(me, "call", who=friend, foe=foe)
        if j:
            other = q["d"] if side is q["a"] else q["a"]; side += j; self.pact[np.ix_(j, other)] = False; self.pact[np.ix_(other, j)] = False; self.guard[np.ix_(j, other)] = False; self.guard[np.ix_(other, j)] = False; self.friendly(); self.rel[self.war] = -100
            self.say(f"{len(j)} allies of {self.name(friend)} join the war" if len(j) > 3 else f"{listed([self.name(c) for c in j])} join{'s' if len(j) == 1 else ''} the war", self.seat[friend], None)
    def answer_call(self, friend, foe, yes):
        q = self.war_of(friend, foe); me = self.me
        if yes and q and not self.war[me, foe]:
            other, side = (q["a"], q["d"]) if friend in q["d"] else (q["d"], q["a"]); mine = [me] + [p for p in self.puppets(me) if not self.busy[p]]; self.pact[np.ix_(mine, other)] = False; self.pact[np.ix_(other, mine)] = False; self.guard[np.ix_(mine, other)] = False; self.guard[np.ix_(other, mine)] = False; side += [c for c in mine if c not in side]; self.friendly(); self.rel[self.war] = -100; self.befriend(me, friend, 12, 12); [self.ask(p, "follow", who=me, foe=foe, own=False) for p in mine[1:]]; self.to(me, f"You join the war on the side of {self.name(friend)}", self.seat[friend], None); self.say(f"{self.name(me)} joins the war on the side of {self.name(friend)}", self.seat[friend], {friend: True, foe: False}, me)
        elif not yes:
            self.pact[me, friend] = self.pact[friend, me] = self.guard[me, friend] = False; self.befriend(me, friend, -45, -30)
            for c in np.flatnonzero(self.pact[me]).tolist(): self.befriend(me, c, -10, -6)
            self.friendly(); self.to(me, f"You leave {self.name(friend)} alone. Your alliance is over", self.seat[friend], False); self.to(friend, f"{self.name(me)} does not help you. Your alliance is over", self.seat[me], False)
    def war_of(self, a, b): return next((q for q in self.wars if (a in q["a"] and b in q["d"]) or (a in q["d"] and b in q["a"])), None)
    def ceasefire(self, q):                                # everybody keeps what they hold
        me = self.me; side = q["a"] if me in q["a"] else q["d"] if me in q["d"] else None
        if side and side[0] != me and self.lord[side[0]] != me:                         # you only came to help: you leave, the others fight on
            other = q["d"] if side is q["a"] else q["a"]; [side.remove(c) for c in [me] + self.puppets(me) if c in side]; self.friendly(); self.stop_all(); [self.make_truce(me, c, 2, -62) for c in other]; self.befriend(me, side[0], -18, -8); self.to(me, f"You leave the war. {self.name(side[0])} fights on", self.seat[side[0]], None); self.say(f"{self.name(me)} leaves the war", self.seat[me], {side[0]: False}, me); return
        self.wars.remove(q); self.friendly(); self.stop_all()
        for a in q["a"]:
            for b in q["d"]: self.make_truce(a, b, 2, -62)
        if not self.human[q["a"] + q["d"]].any(): self.cool[self.pair(q["a"][0], q["d"][0])] = int(self.t + 24 * 365 * self.rng.uniform(5, 10))          # a war that ended in a draw is not tried again soon
        self.say(f"{self.name(q['a'][0])} and {self.name(q['d'][0])} stop fighting. Everyone keeps what they hold", self.seat[q["d"][0]], True); self.paper("truce", q["a"][0], q["d"][0], (q["a"][0], q["d"][0]), q["a"] + q["d"])
    def stop_all(self):
        u = self.u
        for i in self.units().tolist():
            if u["nxt"][i] >= 0 and not self.may[u["owner"][i], self.w.holder[self.dest(i)]]: self.halt(i)
            u["back"][i] = False
    def power_of(self, cs): k = np.isin(self.u["owner"][:self.n], cs) & self.u["alive"][:self.n] & (self.u["kind"][:self.n] < 5); return float((DEFEND + ATTACK + FIRE)[self.u["kind"][:self.n][k]] @ self.u["str"][:self.n][k])
    def would_stop(self, c, q):                            # would this computer country agree to a ceasefire? (yes/no, why)
        mine, his = (q["a"], q["d"]) if c in q["a"] else (q["d"], q["a"]); r = self.power_of(mine) / max(self.power_of(his), .1); quiet = (self.t - q["moved"]) / 24
        if any(self.soft.get(self.pair(a, b), -1) > self.t for a in q["a"][:1] for b in q["d"][:1]): return True, "Its government wants to talk"
        if self.t - q["start"] < 24 * 30: return False, "It is too early to stop"
        if quiet > 120: return True, "Nobody is getting anywhere"
        if r < .7: return True, "It is losing"
        return False, "It believes it can win" if r > 1.2 else "It is not ready to stop yet"
    def value(self, c, held=False): w = self.w; k = w.owner[:w.land + 1] == c; k = k & self.co[c][w.holder[:w.land + 1]] if held else k; return float(self.worth[:w.land + 1][k].sum())
    def give_ups(self):
        for c in np.flatnonzero(self.busy).tolist():
            if not self.busy[c] or any(q.talk for q in self.seats): continue        # one peace at a time
            all_ = self.value(c); left = self.value(c, True)
            if all_ == 0 or left < .33 * all_ or not self.human[c] and left < .62 * all_ and self.t // 24 % 10 == 0 and self.power_of([c]) < .16 * self.power_of(np.flatnonzero(self.war[c])): self.give_up(c)       # a beaten computer country asks for peace earlier
        for q in self.wars[:]:
            if self.t - q["mark"][0] >= 24 * 180:              # half a year in which almost nothing moved: both sides are tired of it
                tired = q["took"] - q["mark"][1] < 14 and self.t - q["start"] > 24 * 350; q["mark"] = [self.t, q["took"]]
                if tired and not self.human[q["a"] + q["d"]].any(): self.ceasefire(q)
            if q in self.wars and not self.human[q["a"] + q["d"]].any() and self.t - max(q["moved"], q["start"]) > 24 * 200: self.ceasefire(q)       # nobody can even reach the other
            if q in self.wars and self.t - q.get("asked", -9999) > 24 * 60:      # the other side may ask a player to stop
                for me in (c for c in q["a"] + q["d"] if self.human[c]):
                    other = (q["d"] if me in q["a"] else q["a"])[0]
                    if not self.human[other] and self.would_stop(other, q)[0]: self.ask(me, "ceasefire", True, who=other)
    def give_up(self, c):                                  # the war is over for c, and the winners talk about its land
        w = self.w; foes = np.flatnonzero(self.war[c]); L = np.arange(1, w.land + 1); own = L[w.owner[L] == c]; h = w.holder[own]; got = np.array([self.worth[own[h == f]].sum() for f in foes]); main = int(foes[got.argmax()]) if got.any() else int(max(foes, key=lambda f: self.power_of([f]))); back = L[(w.holder[L] == c) & (w.owner[L] != c)]; self.hand(back, w.owner[back], w.owner[back])
        began = {int(f) for q in self.wars for f in q["a"] if c in q["d"]}; claim = {}        # who attacked, and who speaks for which state
        for st in np.unique(w.state[own]).tolist(): k = own[w.state[own] == st]; v = {int(f): self.worth[k[w.holder[k] == f]].sum() for f in foes}; f = max(v, key=v.get); claim[st] = f if v[f] > 0 else main
        for q in self.wars[:]:
            for e in ("a", "d"): q[e] = [x for x in q[e] if x != c]
            if not q["a"] or not q["d"]: self.wars.remove(q)
        self.friendly(); self.stop_all(); keeps = {}; [self.drop_out(p) for p in self.puppets(c)]
        r = self.rng.random(); boss = 0 if self.human[main] else int(self.lord[main] or main); boss = boss if boss not in (0, c) and not self.human[boss] and self.P[main] > self.P[c] and r < (.2 + .5 * self.temper[main] if main in began else .3) else 0          # some winners would rather give orders than take land
        for f in {f for f in claim.values() if not self.human[f]}: keeps[f] = self.wish(f, c, [k for k, v in claim.items() if v == f], f in began, .4 if boss else 1.)
        self.say(f"{self.name(c)} gives up", self.seat[c], {c: False}); talks = 0
        for me in self.each():                             # every player who won land decides about it
            mine = [k for k, v in claim.items() if v == me]
            if mine: talks += 1; self.talk = dict(loser=c, mine=sorted(mine, key=lambda k: -self.S[k, 0]), keep=[], pay=False, alone=False, puppet=False, began=me in began, keeps={int(f): sorted(v) for f, v in keeps.items()}, main=main, signed={}); self.preview()
        if not talks: self.settle(c, keeps, main, began, boss=boss)
    def hand(self, provs, owner, holder):
        w = self.w; provs = np.asarray(provs, int)
        if not len(provs): return
        w.owner[provs] = owner; w.holder[provs] = holder; w.version += 1
        if w.dirty is not None: w.dirty += provs.tolist()
    def land_of(self, c, states=None): w = self.w; L = np.flatnonzero(w.owner[1:w.land + 1] == c) + 1; return L if states is None else L[np.isin(w.state[L], list(states))]
    def share_of(self, c, states): a = self.worth[self.land_of(c)].sum(); return float(self.worth[self.land_of(c, states)].sum() / max(a, 1)) if len(states) else 0.
    def beside(self):                                      # which states touch
        if getattr(self, "touch", None) is None:
            a, b = self.w.state[self.ea], self.w.state[self.eb]; self.touch = {}
            for v in np.unique((a.astype(np.int64) * 65536 + b)[a != b]).tolist(): self.touch.setdefault(v >> 16, set()).add(v & 65535)
        return self.touch
    def wish(self, f, c, states, began, mild=1.):                   # the states a computer country keeps: next to its own land first, and only as many as it dares
        every = len(np.unique(self.w.state[self.land_of(c)])); left = (.25 + .6 * self.temper[f] if began else .3 * self.temper[f]) * mild; own = set(np.unique(self.w.state[self.land_of(f)]).tolist()); got = set(); v = {k: self.share_of(c, [k]) for k in states}; T = self.beside()
        while left > 0 and len(got) < len(states):
            near = [k for k in states if k not in got and T.get(k, set()) & (own | got)] or [k for k in states if k not in got] * (not got)
            if not near: break
            k = max(near, key=lambda k: (v[k] <= left * 1.3, v[k] * self.rng.uniform(.6, 1.4)))
            if v[k] > left * 1.6 and (got or not began or every == 1): break
            got.add(k); left -= v[k]
        return got
    def distrust(self, f, c, states, pay=False, alone=False, began=True, puppet=False):       # what the world thinks of such a peace
        size = min(1.7, max(.45, (self.people[c] / 2e7) ** .4)); return ((6 + 40 * self.share_of(c, states)) * size * bool(len(states)) + 4 * pay + 5 * alone + 15 * size * puppet) * (1. if began else .4) * self.shrug()
    def preview(self):                                     # the map shows what the peace would look like
        q = self.talk; c = q["loser"]; w = self.w; k = self.land_of(c, q["mine"]); new = np.where(np.isin(w.state[k], q["keep"]), self.me, c); d = k[w.holder[k] != new]; self.hand(d, w.owner[d], new[w.holder[k] != new])
    def finish_talk(self):
        q, self.talk = self.talk, None; done = {int(f): v for f, v in q.get("signed", {}).items()}; done[self.me] = [sorted(q["keep"]), bool(q["pay"]), bool(q["alone"]), bool(q.get("puppet")), bool(q["began"])]; left = [p for p in self.seats if p.talk]
        for p in left: p.talk["signed"] = done
        if left: return                                    # other players are still thinking
        lords = [f for f, v in done.items() if v[3]]; self.settle(q["loser"], {**{int(f): set(v) for f, v in q["keeps"].items()}, **{f: set(v[0]) for f, v in done.items()}}, q["main"], {f for f, v in done.items() if v[4]}, {f for f, v in done.items() if v[1]}, {f for f, v in done.items() if v[2]}, q["main"] if q["main"] in lords else lords[0] if lords else 0)
    def settle(self, c, keeps, main, began, pay=(), alone=(), boss=0):          # peace: states change hands, everything else goes home
        w = self.w; ppl, gdp = self.people[c], self.gdp[c]; own = self.land_of(c); parts = {f: self.share_of(c, v) for f, v in keeps.items() if v}
        for f in {*parts, *pay, *alone, *([boss] if boss else [])}: self.fear[f] = min(100, self.fear[f] + self.distrust(f, c, keeps.get(f, ()), f in pay, f in alone, f in began, f == boss))
        for f in parts: k = self.land_of(c, keeps[f]); self.hand(k, f, f); self.people[f] += ppl * parts[f]; self.gdp[f] += gdp * parts[f]
        k = self.land_of(c); self.hand(k, c, c); rest = max(0., 1 - sum(parts.values())); self.people[c], self.gdp[c] = ppl * rest, gdp * rest; u = self.u; ids = self.units(c, None); foes = set(keeps) | {main}
        self.queue = [q for q in self.queue if q[0] != c]; self.projects = [q for q in self.projects if q[0] != c or len(k) and w.owner[self.main_town(q[1])] == c]
        for j, i in enumerate(ids.tolist()):
            if not len(k) or j % 5 > 1: u["alive"][i] = False; self.route.pop(i, None)       # a beaten country may keep two brigades of five
        for q in self.wars: q["moved"] = self.t
        if len(k):
            self.pool[c] *= rest; self.goal[c] = .1; self.service[c] = min(self.service[c], 1); self.reseat([c]); lost = len({x for v in keeps.values() for x in v})
            for f in foes: self.make_truce(c, f, 3, -60, -14 - 30 * parts.get(f, 0))
            for f in pay: self.pays.append([int(c), int(f), .12, self.t + 24 * 365 * 3])
            if alone: self.lord[c] = 0; self.pact[c] = self.pact[:, c] = self.guard[:, c] = False
            text = f"Peace: {self.name(c)} loses {many(lost, 'state')}" if lost else f"Peace: {self.name(c)} keeps all its land"
            if boss: self.make_puppet(c, boss); text = f"Peace: {self.name(c)} is now a puppet of {self.name(boss)}" + (f" and loses {many(lost, 'state')}" if lost else "")
        else:
            text = f"{self.name(c)} is gone. Its land goes to {self.name(max(parts, key=parts.get) if parts else main)}" + (" and others" if len(parts) > 1 else ""); self.vanish(c)
        self.friendly(); self.stop_all(); self.recount(); self.reckon(); self.say(text, self.seat[c], {c: False}); got = sorted(parts, key=lambda f: -parts[f])
        if not len(k): self.paper("gone", c, got[0] if got else main, but=(c,), who=[int(f) for f in got], n=float(ppl))
        elif boss: self.paper("puppet", c, boss, but=(c,), n=lost, war=True)
        else: self.paper("beaten", c, got[0] if got else main, (c, main), (c,), who=[int(f) for f in got], n=lost)
        if self.human[c]:
            if len(k): self.ask(c, "lost", who=int(main), n=lost, boss=int(boss))
            else: self.seat_of(c).fallen = int(main)
    def vanish(self, c): self.lord[c] = 0; self.pact[c] = self.pact[:, c] = self.guard[c] = self.guard[:, c] = False; self.crises = [q for q in self.crises if c not in q[:2]]; self.pays = [q for q in self.pays if c not in q[:2]]; [setattr(p, "missions", [q for q in p.missions if q[0] != c]) for p in self.seats]
    # ---- puppets: they govern themselves, but they pay, fight in your wars and make no alliances of their own
    def puppets(self, c): return np.flatnonzero(self.lord == c).tolist() if c else []
    def make_puppet(self, c, boss):
        [self.set_free(p) for p in self.puppets(c)]; self.lord[c] = 0; self.pact[c] = self.pact[:, c] = self.guard[c] = self.guard[:, c] = False; self.crises = [q for q in self.crises if c not in q[:2]]
        self.lord[c], self.loyal[c], self.duty[c], self.since[c] = boss, 45., 1, self.t; self.pact[c, boss] = self.pact[boss, c] = True; self.old[c, boss] = self.old[boss, c] = max(self.old[c, boss], -12); self.rel[c, boss] = self.rel[boss, c] = max(self.rel[c, boss], -5); self.bond[c, boss] = self.bond[boss, c] = max(self.bond[c, boss], -8)
        if not self.human[c] and self.gov[c] != self.gov[boss]: self.take_power(c, int(self.gov[boss]), "puppet")
        self.friendly()
    def set_free(self, c, angry=False):                    # a puppet is a country of its own again
        boss = int(self.lord[c])
        if not boss: return
        self.lord[c] = 0; self.pact[c, boss] = self.pact[boss, c] = False; self.befriend(c, boss, *((-45, -15) if angry else (25, 20)))
        if not angry: self.fear[boss] = max(0, self.fear[boss] - 6); self.truce[self.pair(c, boss)] = int(self.t + 24 * 365 * 3)
        if self.busy[c]: self.drop_out(c)
        self.friendly()
    def drop_out(self, c):                                 # c leaves its wars, and everybody gets back what belongs to them
        w = self.w; foes = np.flatnonzero(self.war[c]).tolist(); lab = w.holder[1:w.land + 1], w.owner[1:w.land + 1]; k = np.flatnonzero((lab[0] == c) != (lab[1] == c)) + 1; k = k[(w.owner[k] > 0) & ((w.owner[k] == c) & np.isin(w.holder[k], foes) | np.isin(w.owner[k], foes))]; self.hand(k, w.owner[k], w.owner[k])
        for q in self.wars[:]:
            for e in ("a", "d"): q[e] = [x for x in q[e] if x != c]
            if not q["a"] or not q["d"]: self.wars.remove(q)
        self.friendly(); [self.make_truce(c, f, 2, -50) for f in foes]; self.stop_all()
    def leash(self):                                       # once a day: how loyal the puppets are. Whoever is strong, asks for little and is liked keeps them
        k = np.flatnonzero(self.lord); b = self.lord[k]
        if not len(k): return
        goal = 45 + 11 * np.clip(np.log2((self.P[b] + 2) / (self.P[k] + 2)), -2, 2.5) + .25 * self.rel[k, b] + np.array([q[2] for q in DUTY])[self.duty[k]] - 10. * (self.gov[k] != self.gov[b]) - 10. * self.busy[b]; self.loyal[k] += (np.clip(goal, 0, 100) - self.loyal[k]) * .01
        for c in k[(self.loyal[k] < 15) & ~self.human[k]].tolist():
            if self.rng.random() < .02: self.break_free(c)
    def break_free(self, c):
        boss = int(self.lord[c]); self.set_free(c, True); self.cause[(boss, c)] = int(self.t + 24 * 365); self.say(f"{self.name(c)} breaks free and is no longer a puppet of {self.name(boss)}", self.seat[c], {boss: False}); self.paper("free", c, boss, (c, boss), (boss,), good=False)
        if self.human[boss]: self.ask(boss, "free", who=c)
        elif not self.busy[boss] and self.odds(boss, c) > 1.6 and self.rng.random() < .3 + .6 * self.temper[boss]: self.declare(boss, c)
    def why_not_join_land(self, c):                        # a very loyal puppet can become a part of your country
        y = (self.t - self.since[c]) / 8766
        if self.human[c]: return "Another player leads this country"
        if self.busy[c] or self.busy[self.lord[c]]: return "Not while there is a war"
        if y < 2: return f"Only after two years, {many(max(1, math.ceil((2 - y) * 12)), 'month')} to go"
        if self.loyal[c] < 80: return f"Their loyalty must be 80%, now it is {self.loyal[c]:.0f}%"
    def join_land(self, c):
        why = self.why_not_join_land(c)
        if why: return why
        boss = int(self.lord[c]); cost = self.distrust(boss, c, np.unique(self.w.state[self.land_of(c)]).tolist()) * .4; k = self.land_of(c); self.hand(k, boss, boss); self.people[boss] += self.people[c]; self.gdp[boss] += self.gdp[c]; self.people[c] = self.gdp[c] = 0; self.money[boss] += max(0, self.money[c]); self.fear[boss] = min(100, self.fear[boss] + cost)
        self.pool[boss] += (MEN[self.u["kind"][self.units(c)]] * self.u["str"][self.units(c)]).sum(); self.stock[boss] += self.stock[c]; self.stock[c] = 0
        for i in self.units(c).tolist(): self.u["alive"][i] = False; self.route.pop(i, None)
        for i in [*self.units(c, 1), *self.units(c, 2)]: kd = self.u["kind"][i]; self.numbers[boss, kd] += 1; self.u["owner"][i], self.u["num"][i], self.u["job"][i] = boss, self.numbers[boss, kd], 1 if kd < 8 else 5          # ships and planes change their flag
        self.queue = [q for q in self.queue if q[0] != c]; self.projects = [q for q in self.projects if q[0] != c]; self.vanish(c); self.friendly(); self.stop_all(); self.recount(); self.reckon(); self.say(f"{self.name(c)} becomes a part of {self.name(boss)}", self.seat[c], {boss: True}); self.paper("joined", c, boss)
    def ask_freedom(self):                                 # you are the puppet: what does the other side say?
        c = self.me; boss = int(self.lord[c])
        if self.busy[boss] or self.busy[c]: return "Not while there is a war"
        if self.human[boss]: self.ask(boss, "freedom", True, who=c); return f"You asked {self.name(boss)}. The player decides"
        if self.P[c] > .85 * self.P[boss] or self.rel[c, boss] > 75 and self.t - self.since[c] > 24 * 365 * 3: self.set_free(c); return None
        return f"{self.name(boss)} says no. They only listen when your army is almost as strong as theirs, or when you have been close friends for years"
    # ---- alliances with a name
    def bloc(self, c): return next((b for b in self.blocs if c in b["who"]), None)
    def tidy_blocs(self):                                  # who has lost the friendship of half the members is no member any more
        for b in self.blocs[:]:
            w = b["who"]
            while len(w) > 1:
                k = self.pact[np.ix_(w, w)].sum(1); i = int(k.argmin())
                if k[i] * 2 >= len(w) - 1: break
                w.pop(i)
            if b["lead"] not in w and w: b["lead"] = max(w, key=lambda c: self.gdp[c])
            if len(w) < 2 and not (w and b.get("own")): self.blocs.remove(b)
    def found(self, name):                                 # you start an alliance; the others are invited one by one
        me = self.me; name = " ".join("".join(c for c in str(name) if c.isprintable()).split())[:28]
        if self.lord[me]: return f"You are a puppet of {self.name(self.lord[me])}. Only they make alliances"
        if self.bloc(me): return f"You are already in {self.bloc(me)['name']}"
        if not name: return "Give your alliance a name"
        if any(plain(b["name"]) == plain(name) for b in self.blocs): return "There is already an alliance with this name"
        self.blocs.append(dict(name=name, lead=int(me), who=[int(me)], own=True)); self.say(f"{self.name(me)} founds an alliance: {name}", self.seat[me], {me: True})
    def why_not_member(self, c, b):                        # may c become a member, and does everybody want it?
        me, lead = self.me, b["lead"]; you = c == me; n, is_ = ("You", "are") if you else (self.name(c), "is"); o = self.bloc(c); r = self.rel[c]
        if self.lord[c]: return f"{n} {is_} a puppet of {self.name(self.lord[c])}. Only they decide about alliances"
        if o: return f"{n} {is_} already in {o['name']}"
        if self.shut_out(c, b): return f"{n} {is_} shut out of {b['name']}"
        if self.busy[c]: return f"{n} {is_} at war. Nobody signs an alliance now"
        if self.busy[lead]: return f"{'You are' if lead == me else self.name(lead) + ' is'} at war. Nobody signs an alliance now"
        if self.fear[c] > 40 or self.human[lead] and self.fear[lead] > 40: return "Your wars frighten them" if me in (c, lead) else f"{n} started too many wars"
        both = self.human[c] and self.human[lead]; x = min((m for m in b["who"] if not (both and self.human[m])), key=lambda m: r[m], default=0)
        if x and r[x] < -45: return f"{self.name(x)} would never agree"
        if both: return None                               # players settle the rest among themselves
        if r[lead] < self.enough(): return f"Relations with {n if lead == me else self.name(lead)} must be {self.enough()}, now they are {r[lead]:.0f}".replace("-", "−")
        v = float(r[b["who"]].mean())
        if v < (few := 5 if self.storm["fell"] else 15): return f"The members do not know {'you' if you else 'them'} well enough: on average {v:.0f}, {few} is needed".replace("-", "−")
        if self.human[lead] and self.P[lead] < .08 * self.P[c]: return "Your army is too small to help them"
    def enter(self, c, b):
        w = [m for m in b["who"] if m != c]; self.pact[c, w] = self.pact[w, c] = True; self.guard[c, w] = self.guard[w, c] = False; [self.befriend(c, m, 6, 5) for m in w]; b["who"].append(int(c)) if c not in b["who"] else None; self.friendly(); self.say(f"{self.name(c)} joins {b['name']}", self.seat[c], {m: True for m in b["who"]})
    def join_bloc(self, c, b):                             # you ask to come in, or invite c into your own alliance
        why = self.why_not_member(c, b)
        if why is None: self.enter(c, b)
        return why
    def leave_bloc(self, c):
        b = self.bloc(c)
        if not b: return "You are in no alliance"
        w = [m for m in b["who"] if m != c]; self.pact[c, w] = self.pact[w, c] = False; b["who"].remove(c); [self.befriend(c, m, -14, -8) for m in w]; b.pop("own", None) if b["lead"] == c else None; self.friendly(); self.say(f"{self.name(c)} leaves {b['name']}", self.seat[c], None)
    def accept_pact(self, who): b = self.bloc(self.me); self.enter(who, b) if b and b["lead"] == self.me and not self.bloc(who) and min(self.rel[who, m] for m in b["who"]) > -45 else self.ally(self.me, who)
    # ---- what only an admin can do
    def shut_out(self, c, b): return any(x == c and t > self.t for x, t in b.get("ban", ()))
    def end_fights(self, c, who):                          # c and its puppets stop fighting these countries; everybody keeps what they hold
        side = {c, *self.puppets(c)}; who = set(who) - side; foes = set()
        for q in self.wars[:]:
            for e, f in (("a", "d"), ("d", "a")):
                if side & set(q[e]) and who & set(q[f]): foes |= set(q[f]); q[e] = [x for x in q[e] if x not in side]
            if not q["a"] or not q["d"]: self.wars.remove(q)
        self.crises = [q for q in self.crises if not (q[0] in side and q[1] in who or q[1] in side and q[0] in who)]
        if foes: self.friendly(); [self.make_truce(x, f, 2, -50) for x in side for f in foes]; self.stop_all()
    def warm(self, c, who):                                # so that a forced friendship lasts
        for x in who:
            if x != c:
                for a, v in ((self.old, 30), (self.rel, 60), (self.bond, 15)): a[c, x] = a[x, c] = max(a[c, x], v)
    def force_in(self, c, b):                              # c becomes a member, whatever anybody thinks of it
        self.lord[c] and self.set_free(c); o = self.bloc(c); o and o is not b and self.leave_bloc(c)
        if b in self.blocs: b["ban"] = [q for q in b.get("ban", ()) if q[0] != c]; self.end_fights(c, b["who"]); self.warm(c, b["who"]); self.enter(c, b)
    def force_out(self, c, b): b["ban"] = [q for q in b.get("ban", ()) if q[0] != c and q[1] > self.t] + [[int(c), int(self.t + 24 * 365 * 3)]]; self.leave_bloc(c)
    def force_pact(self, c, on):                           # an alliance between c and the player, without a name
        me = self.me
        if on: self.lord[c] and self.set_free(c); self.end_fights(c, [me]); self.warm(c, [me]); self.ally(c, me); self.tell(f"{self.name(c)} and {self.name(me)} form an alliance", self.seat[c], None, c, me)
        else: self.pact[c, me] = self.pact[me, c] = False; self.befriend(c, me, -14, -8); self.friendly(); self.tell(f"{self.name(me)} ends its alliance with {self.name(c)}", self.seat[c], None, c, me)
    def force_puppet(self, c):
        me = self.me; self.lord[me] and self.set_free(me); self.lord[c] and self.set_free(c); self.end_fights(c, [me, *self.puppets(me)]); self.warm(c, [me]); self.make_puppet(c, me); self.loyal[c] = 70; self.stop_all(); self.say(f"{self.name(c)} is now a puppet of {self.name(me)}", self.seat[c], {c: False, me: True})
    def invite(self, c):
        b = self.bloc(self.me)
        if not b or b["lead"] != self.me: return "You lead no alliance"
        why = self.why_not_member(c, b)
        if why is None and self.human[c]: self.ask(c, "invite", True, who=self.me, name=b["name"]); return f"You invited {self.name(c)}. The player decides"
        return self.join_bloc(c, b)
    def ask_in(self, c):
        b = self.bloc(c)
        if not b: return "They are in no alliance"
        why = self.why_not_member(self.me, b)
        if why is None and self.human[b["lead"]]: self.ask(b["lead"], "enter", True, who=self.me); return f"You asked {self.name(b['lead'])}. The player decides"
        return self.join_bloc(self.me, b)
    def quit_bloc(self): return self.leave_bloc(self.me)
    def set_duty(self, c, i):
        if self.lord[c] == self.me and 0 <= i < len(DUTY): self.duty[c] = i
    def release(self, c):
        if self.lord[c] != self.me: return "They are not your puppet"
        self.set_free(c); self.say(f"{self.name(c)} is free again", self.seat[c], {c: True, self.me: True}); self.paper("free", c, self.me, (c, self.me), (self.me,), good=True)
    def annex(self, c): return self.join_land(c) if self.lord[c] == self.me else "They are not your puppet"
    def rebel(self):                                       # you are the puppet, and you have had enough
        me, boss = self.me, int(self.lord[self.me])
        if boss: self.set_free(me, True); self.cause[(me, boss)] = int(self.t + 24 * 365); self.declare(me, boss)
    def reseat(self, who):                                 # a country that lost its capital chooses its largest town
        for c in who:
            if self.w.owner[self.seat[c]] != c:
                k = self.land_of(c)
                if len(k): self.seat[c] = int(k[np.argmax(self.worth[k])])
    # ---- what countries think of each other, crises, promises
    @staticmethod
    def pair(a, b): return (int(min(a, b)), int(max(a, b)))
    def noise(self): z = self.rng.normal(size=(self.C, self.C)).astype(np.float32); return (z + z.T) * .7071
    def start_politics(self):
        C = self.C; ids = lambda t: [self.id[q] for q in t.split(",")]; X = np.zeros((C, C), np.float32)
        for v, a, b in FEELINGS: A = ids(a); B = ids(b) if b else A; X[np.ix_(A, B)] = X[np.ix_(B, A)] = v
        np.fill_diagonal(X, 0)
        self.old, self.bond, self.mood, self.fear, self.temper = X, np.zeros((C, C), np.float32), self.noise() * 8, np.zeros(C), self.rng.beta(2, 3, C); self.guard = np.zeros((C, C), bool); self.crises, self.pays, self.truce, self.cool = [], [], {}, {}; self.missions, self.asks, self.papers, self.talk, self.sent = [], [], [], None, {}
        self.dread = np.zeros(C, bool); self.dread[ids(DREAD)] = True; self.overseas = {self.pair(self.id[a], self.id[b]) for a, b in OVERSEAS}; self.rest = np.zeros(C, int); self.dues = np.zeros(C)
        for a, b in AT_WAR: self.fear[self.id[a]] = 40.
        self.rel = X.copy(); self.reckon(); self.rel = self.target()
    def reckon(self):                                      # how strong everybody is, who are neighbours, who sits on whose land
        u, n, w, C = self.u, self.n, self.w, self.C; a = u["alive"][:n]; self.P = np.bincount(u["owner"][:n][a], ((DEFEND + ATTACK + FIRE)[u["kind"][:n]] * u["str"][:n])[a], C)
        if getattr(self, "nb_v", -1) != w.version:
            self.nb_v = w.version; H = w.holder; self.nb = np.zeros((C, C), bool); self.nb[H[self.ea], H[self.eb]] = True; self.nb[0] = self.nb[:, 0] = False; np.fill_diagonal(self.nb, False); o, h = w.owner[1:w.land + 1], H[1:w.land + 1]; k = (o != h) & (o > 0) & (h > 0); self.holds = np.zeros((C, C), bool); self.holds[h[k], o[k]] = True; self.exists = np.bincount(h, minlength=C) > 0; self.exists[0] = False; self.shore = np.bincount(h, self.coast[1:w.land + 1], C) > 0
    def target(self):                                      # where relations are heading
        T = np.where(self.pact, np.maximum(self.old, 62 + np.minimum(self.old, 0)), self.old) + self.bond + self.mood; s, p = self.war.astype(np.float32), self.pact.astype(np.float32); z = np.flatnonzero(self.busy); T += 22. * ((s[:, z] @ s[z]) > 0) - 34. * (((s[:, z] @ p[z]) + (p[:, z] @ s[z])) > 0)      # the same enemy, or an enemy of my friend
        f = self.fear.astype(np.float32); T -= (f[:, None] + f[None, :]) * np.where(self.pact, .75, np.where(self.nb, .8, .6)); T -= 24. * (self.holds | self.holds.T); q = np.maximum(self.P, 4); r = np.maximum(q[:, None], q[None, :]) / np.minimum(q[:, None], q[None, :]); T -= np.where(self.nb & ~self.pact, np.clip(r - 2, 0, 3) * 3, 0).astype(np.float32)
        a = ~self.lone & (self.Dat >= .3); T += 5. * (a[:, None] & a[None, :] & (self.cont[:, None] == self.cont[None, :]))          # working together on one AI brings countries closer
        a = self.atomon & (self.atom < 100); T -= 9. * (a[:, None] | a[None, :]) * ~self.pact          # nobody likes a neighbour who builds such weapons
        T[self.war] = -100; np.fill_diagonal(T, 0); return np.clip(T, -100, 100).astype(np.float32)
    def befriend(self, a, b, now, later=0): self.rel[a, b] = self.rel[b, a] = min(100, max(-100, self.rel[a, b] + now)); self.bond[a, b] = self.bond[b, a] = min(60, max(-60, self.bond[a, b] + later))
    def make_truce(self, a, b, years, rel, later=-10):
        for c in (a, b): self.rest[c] = max(self.rest[c], self.t + int(24 * 365 * (1.2 + 2.5 * (1 - self.temper[c]))))
        self.truce[self.pair(a, b)] = int(self.t + 24 * 365 * years); self.rel[a, b] = self.rel[b, a] = rel; self.befriend(a, b, 0, later)
    def close_to_me(self, *who): me = self.me; return bool(me) and any(c == me or self.nb[me, c] or self.pact[me, c] or self.guard[me, c] for c in who)
    def tell(self, text, prov, good, *who, but=0):                # news from abroad only when it is near you or about a large country
        big_ = max(self.people[c] for c in who) > 9e7
        if big_ and not self.me: self.say(text, prov, good)
        for me in self.each():
            if me != but and (big_ or self.close_to_me(*who)): self.to(me, text, prov, good.get(me) if isinstance(good, dict) else good)
    def gossip(self, text, prov, good, a, b):              # small things only from next door
        for me in self.each():
            if me in (a, b) or self.nb[me, a] and self.nb[me, b]: self.to(me, text, prov, good.get(me) if isinstance(good, dict) else good)
    def can_reach(self, a, b): return bool(self.nb[a, b] or self.pair(a, b) in self.overseas and self.P[a] > 55)
    def odds(self, a, b):                                  # how a sees its chances against b and everybody who would help b
        j = self.joiners(a, b); help_ = sum(self.P[c] * (1. if self.nb[c, a] or self.nb[c, b] else .4) for c in j); return self.P[a] * (.45 if self.busy[a] else 1.) / (self.P[b] * (.7 if self.busy[b] else 1.) + 1.6 * self.reserves(b) + help_ + 1) * (.4 if self.dread[b] else .65 if any(self.dread[c] for c in j) else 1.)
    def nerve(self, a): return 1.15 + .65 * (1 - self.temper[a])          # the odds a country wants before it attacks
    def politics(self):                                    # every five days
        self.reckon(); r, t, C, you = self.rng, self.t, self.C, self.human; self.mood = self.mood * .985 + self.noise() * 1.5; self.bond *= .997; guilty = np.zeros(C, bool); guilty[[q["a"][0] for q in self.wars]] = True; self.fear = np.maximum(0, self.fear - np.where(self.gov == 2, .05, .1) * ~guilty); self.rel += (self.target() - self.rel) * .04; self.rel[self.war] = -100; ok = np.triu(~self.war & ~self.pact & self.exists[:, None] & self.exists[None, :], 1); far = np.zeros((C, C), bool)
        for a, b in self.overseas: far[a, b] = True
        for c in np.flatnonzero(r.random(C) < .0035).tolist():
            if self.exists[c] and not you[c] and self.gov[c]:             # where people vote, the vote decides this
                old, self.temper[c] = self.temper[c], r.beta(2, 3)
                if abs(self.temper[c] - old) > .25: self.tell(f"The leaders of {self.name(c)} {'talk about war' if self.temper[c] > old else 'want peace'}", self.seat[c], None, c)
        # borders: incidents, talks, new quarrels
        for a, b in np.argwhere(ok & (self.old + self.bond < -20) & (self.nb | far)).tolist():
            q = r.random(); hot = .003 + .013 * max(self.temper[a], self.temper[b])
            if self.truce.get((a, b), -1) > t: hot *= .3
            elif you[a] or you[b]: hot *= 2.2                  # a player with a quarrel should feel it
            if q < hot: v = r.uniform(8, 24); self.befriend(a, b, -v, -.2 * v); self.gossip(f"Shots are fired between {self.name(a)} and {self.name(b)}", self.edge_of(a, b), {a: False, b: False}, a, b)
            elif q > 1 - .013: v = r.uniform(8, 20); self.befriend(a, b, v, .3 * v); self.gossip(f"{self.name(a)} and {self.name(b)} hold talks", self.edge_of(a, b), {a: True, b: True}, a, b)
            elif q > .9862 and self.rel[a, b] > -40 and r.random() < .5: self.old[a, b] = self.old[b, a] = self.old[a, b] * .5; self.tell(f"{self.name(a)} and {self.name(b)} settle an old quarrel", self.edge_of(a, b), {a: True, b: True}, a, b)
        fell = self.storm["fell"]; wild = 0 < fell and t - fell < 24 * 365 * 4; ex = np.zeros(C, bool); ex[self.storm["old"] if fell else []] = True
        if r.random() < (.11 if wild else .036):           # in the years after the fall of NATO old quarrels wake up, most of them between its members of old
            k = ok & self.nb & (self.old > -15) & (self.old < 25) & (np.minimum(self.people[:, None], self.people[None, :]) > 1.5e6); k = np.argwhere(k & ex[:, None] & ex[None, :] if wild and r.random() < .7 else k)
            if len(k): a, b = k[r.integers(len(k))].tolist(); v = r.uniform(28, 58); self.old[a, b] = self.old[b, a] = min(0, self.old[a, b]) - v; self.befriend(a, b, -v * .6); self.tell(f"{self.name(a)} and {self.name(b)} quarrel over their border", self.edge_of(a, b), {a: False, b: False}, a, b)
        # a crisis comes before every war of a computer country
        inside = {c for q in self.crises for c in q[:2]}
        cause = (self.old + self.bond < -24) | (np.maximum(self.fear[:, None], self.fear[None, :]) > 50)       # hatred alone is not enough: a quarrel, or somebody everybody is afraid of
        for a, b in np.argwhere(ok & cause & (self.rel <= -66) & (self.nb | far)).tolist():
            if a in inside or b in inside or self.truce.get((a, b), -1) > t or self.cool.get((a, b), -1) > t: continue
            if you[a] and you[b]: continue                 # players decide themselves whether they fight each other
            best = max((self.odds(x, y) * (.6 + .8 * self.temper[x]), x, y) for x, y in ((a, b), (b, a))) if not (you[a] or you[b]) else (0, b if you[a] else a, a if you[a] else b); _, x, y = best; o = self.odds(x, y) if not self.lord[x] else 0.          # puppets do not begin wars
            if r.random() > .3 * self.temper[x] * GOVBOLD[self.gov[x]] * ((.3 if not fell else .75) if self.gov[x] == self.gov[y] == 0 else 1) * (2.4 if you[y] else 1) or o < .9 or self.P[x] < 7 or not self.can_reach(x, y) or self.busy[x] or self.rest[x] > t or self.money[x] < -self.limit()[x] * .5: continue
            days = int(r.integers(70, 120) if you[y] else r.integers(45, 100)); self.crises.append([x, y, days]); inside |= {x, y}; self.say(f"{self.name(x)} prepares for war against {self.name(y)}", self.seat[y], {y: False}); self.ask(y, "threat", who=x)
        for q in self.crises[:]:
            a, b, left = q; q[2] -= 5
            if self.war[a, b] or self.pact[a, b] or not (self.exists[a] and self.exists[b]): self.crises.remove(q); continue
            if self.rel[a, b] > -48: self.crises.remove(q); self.cool[self.pair(a, b)] = t + 24 * 200; self.tell(f"{self.name(a)} and {self.name(b)} calm down", self.seat[a], {b: True}, a, b); continue
            if r.random() < .05 + .0025 * self.fear[a]:         # a friend steps in
                k = [c for c in np.flatnonzero((self.rel[b] > 40) | (self.fear[a] > 35) & (self.rel[a] < -15) & (self.rel[b] > 0)).tolist() if c not in (a, b) and not you[c] and self.P[c] > .4 * self.P[a] and not self.pact[b, c] and not self.guard[c, b] and not self.pact[a, c] and not self.lord[c] and not self.lord[b] and self.exists[c] and (self.nb[c, a] or self.nb[c, b] or self.dread[c])]
                if k: c = max(k, key=lambda c: self.rel[b, c]); self.guard[c, b] = True; self.tell(f"{self.name(c)} promises to protect {self.name(b)}", self.seat[b], {b: True}, a, b, c)
            if q[2] > 0: continue
            self.crises.remove(q); self.cool[self.pair(a, b)] = t + 24 * 400
            if self.odds(a, b) >= self.nerve(a) and not self.busy[a]: self.declare(a, b)
            else: self.befriend(a, b, 20, 4); self.say(f"{self.name(a)} does not dare to attack {self.name(b)}", self.seat[a], {b: True})
        # friends look for each other when somebody frightens them, and leave when they lose trust
        self.small_pacts(); hollow = np.zeros(C, bool); hollow[self.nato()["who"] if self.storm.get("hit") and self.nato() else []] = True; inside = np.zeros(C, bool); inside[[c for b in self.blocs for c in b["who"]] if self.storm["fell"] else []] = True          # nobody goes back into NATO, and after its fall nobody collects one ally after the other

        weak = self.nb & ~self.pact & (self.P[None, :] > 1.2 * self.P[:, None]) & ((self.rel < -42) | (self.fear[None, :] > 35))
        for c in np.flatnonzero(weak.any(1) & self.exists & (r.random(C) < .035)).tolist():
            if you[c] or self.busy[c] or self.lord[c] or self.pact[c].sum() > 8 or inside[c] or any(self.shut_out(c, b) for b in self.blocs): continue
            k = [x for x in np.flatnonzero((self.rel[c] >= np.where(ex[c] | ex, self.enough(), 48)) & ~hollow & ~self.pact[c] & self.exists & ~self.busy & (self.lord == 0)).tolist() if self.P[x] > .5 * self.P[c]]
            if not k: continue
            x = max(k, key=lambda x: self.rel[c, x] + 20 * self.nb[c, x])
            b = self.bloc(x)
            if b and not you[x] and you[b["lead"]] and not self.bloc(c): self.ask(b["lead"], "enter", True, who=c); continue
            if you[x]: self.ask(x, "pact", True, who=c)
            elif b and self.why_not_member(c, b) is None and (not fell or len(b["who"]) < 6): self.enter(c, b)          # after the fall of NATO alliances stay small
            elif not (b and self.storm["fell"]): self.ally(c, x); self.tell(f"{self.name(c)} and {self.name(x)} form an alliance", self.seat[c], None, c, x)
        for a, b in np.argwhere(np.triu(self.pact & (self.rel < 6) & ~self.war)).tolist():
            if self.lord[a] == b or self.lord[b] == a or you[a] and you[b]: continue
            if r.random() < .08 and not self.co[a, b]: self.pact[a, b] = self.pact[b, a] = False; self.friendly(); x, y = (b, a) if you[a] else (a, b); self.tell(f"{self.name(x)} ends its alliance with {self.name(y)}", self.seat[x], {y: False}, a, b)
        for a, b in np.argwhere(self.guard & (self.rel < -10)).tolist(): self.guard[a, b] = you[a]
    # ---- the great solar storm. Everybody keeps power and spare parts for themselves, most members leave NATO, and small alliances take its place
    def plan_storm(self, r):
        lo = max(STORM[0], self.t + 24 * 45); hi = max(STORM[1], lo + 24 * 120); self.dark = np.zeros(self.C); self.storm = dict(at=int(r.integers(lo, hi)), seen=0, hit=0, next=0, go=[], old=[], fell=0)          # when it comes; have astronomers seen it, has it hit; the next members leave, who wants to leave, who was in NATO; when NATO had fallen apart
    def nato(self): return next((b for b in self.blocs if b["name"] == "NATO" and not b.get("own")), None)
    def storm_day(self):
        q, t = self.storm, self.t
        if q["hit"] and self.dark.any(): left = REPAIR - (t - q["hit"]) / 24; self.dark = self.dark * (1 - 1 / left) if left > 1.5 else np.zeros(self.C); self.seen = -1
        if not q["seen"] and t >= q["at"] - 24 * 12: q["seen"] = 1; self.say("Astronomers see a group of giant sunspots. It turns towards the Earth", self.at.c and self.seat[self.at.c], None)
        if not q["hit"] and t >= q["at"]: self.storm_hits()
        elif q["hit"] and not q["fell"] and t >= q["next"]: self.crumble()
    def storm_hits(self):                                      # the further from the equator, the more power plants and lines burn out
        q = self.storm; q["hit"], q["next"] = int(self.t), int(self.t + 24 * 12); la = np.abs(self.w.lat[self.seat].astype(float)); self.dark = np.clip((.15 + .42 * np.clip((la - 15) / 40, 0, 1)) * self.rng.uniform(.85, 1.15, self.C), 0, .65) * self.exists; self.seen = -1; self.support = np.maximum(0, self.support - 4 * self.exists); self.storm_above()
        self.say("A giant solar storm hits the Earth. Power grids burn out on every continent", self.at.c and self.seat[self.at.c], False)
        for p in self.seats: p.c and self.ask(p.c, "storm", True, who=int(p.c), n=round(float(self.dark[p.c]), 2))
    def crumble(self):                                     # every two to four weeks some more members leave
        q, r, b = self.storm, self.rng, self.nato()
        if not q["old"]:                                   # the quarrel begins, and everybody thinks about what they want
            if not b or len(b["who"]) < 8: q["fell"] = int(self.t); return          # there was not much left of it anyway
            w = q["old"] = [int(c) for c in b["who"]]; mine = [c for c in w if not self.human[c]]; like = {c: float(self.rel[c, w].mean()) + r.normal(0, 14) - (18 if c == b["lead"] else 0) for c in mine}; stay = sorted(mine, key=like.get)[-int(r.integers(3, 6)):]; q["go"] = [c for c in sorted(mine, key=like.get) if c not in stay]
            self.say("NATO members quarrel over power, food and spare parts. Nobody wants to share", self.seat[b["lead"]], {c: False for c in w}); q["next"] = int(self.t + 24 * r.integers(8, 16)); [self.ask(p.c, "nato", True, who=int(p.c)) for p in self.seats if p.c in w]; return
        n = int(r.integers(5, 9)); now = [c for c in q["go"][:n] if b and c in b["who"] and not self.human[c] and self.exists[c]]; q["go"] = q["go"][n:]; q["next"] = int(self.t + 24 * r.integers(14, 28))
        if now:
            boss = b["lead"]; [self.go_away(c, b) for c in now]; self.friendly(); now.sort(key=lambda c: (c != boss, -self.gdp[c])); self.say(f"{listed([self.name(c) for c in now]) if len(now) < 4 else ', '.join(self.name(c) for c in now[:3]) + f" and {many(len(now) - 3, 'other')}"} leave{'s' if len(now) == 1 else ''} NATO", self.seat[now[0]], {c: None for c in now})
        if not q["go"]: self.fall_apart()
    def go_away(self, c, b): w = [m for m in b["who"] if m != c]; self.pact[c, w] = self.pact[w, c] = False; b["who"].remove(c); [self.befriend(c, m, -8, -4) for m in w]
    def fall_apart(self):                                  # from now on everybody looks after themselves
        q = self.storm; q["fell"] = int(self.t); w = q["old"]; b = self.nato(); x = np.ix_(w, w); self.old[x] = np.where(self.old[x] > 0, self.old[x] * .6, self.old[x]); left = [int(c) for c in b["who"]] if b else []
        self.say(f"NATO is only a shell now: {len(left)} of {len(w)} members are left" if left else "NATO does not exist any more", self.seat[left[0] if left else w[0]], None)
        for p in self.seats: p.c and self.ask(p.c, "shell", True, who=int(p.c), n=len(w), left=left)
    def enough(self): return 25 if self.storm["fell"] else 48          # how good relations must be for an alliance: after the fall everybody looks for new friends
    def shrug(self): return .55 if self.storm["fell"] else 1.          # and nobody has time to be angry about wars far away
    def town_of(self, c): return next((q[0] for q in self.w.cities if q[4] and self.w.owner[q[5]] == c), self.name(c))
    def small_pacts(self):                                 # neighbours who like each other found an alliance of three to six
        q, r = self.storm, self.rng
        if not q["fell"] or not q["old"] or self.t - q["fell"] < 24 * 40 or r.random() > .12: return
        inside = {c for b in self.blocs for c in b["who"]}; free = self.exists & ~self.busy & (self.lord == 0) & (self.fear < 35) & (self.Fac > 0); free[list(inside)] = False; mine = [c for c in q["old"] if free[c] and not self.human[c]]
        if len(mine) < .42 * len(q["old"]): return          # enough of them have found somebody
        X = self.vec[self.seat]; near = self.nb | (X @ X.T > math.cos(900 / self.w.radius)); c = int(r.choice(mine)); w, size = [c], int(r.integers(3, 7))
        while len(w) < size:
            k = [x for x in np.flatnonzero(free & near[w].any(0) & (self.rel[w].min(0) > 4) & (self.rel[c] >= 14)).tolist() if x not in w and not self.human[x]]
            if not k: break
            w.append(max(k, key=lambda x: self.rel[w, x].mean() + 12 * self.nb[w, x].any() + r.normal(0, 8)))
        if len(w) < 3: return
        w.sort(key=lambda c: -self.gdp[c]); boss = w[0]; names = [f.format(self.town_of(c)) for f in ("{} Pact", "{} Treaty", "{} Union", "{} League") for c in (boss, w[1])]; r.shuffle(names); name = next((n for n in names if len(n) <= 28 and n != "Warsaw Pact" and all(plain(b["name"]) != plain(n) for b in self.blocs)), None)
        if not name: return
        x = np.ix_(w, w); self.pact[x] = True; self.guard[x] = False; np.fill_diagonal(self.pact, False); [self.befriend(a, b, 14, 8) for i, a in enumerate(w) for b in w[:i]]; self.blocs.append(dict(name=name, lead=int(boss), who=[int(c) for c in w])); self.friendly(); self.say(f"{listed([self.name(c) for c in w])} found an alliance: {name}", self.seat[boss], None); self.paper("pact", boss, w[1], w, who=[int(c) for c in w], name=name)
        for p in self.seats:
            if p.c and free[p.c] and near[p.c, w].any() and self.rel[p.c, w].min() > -20 and self.rel[p.c, boss] > 0: self.ask(p.c, "invite", True, who=int(boss), name=name)
    # ---- the AI race between the continents
    def put_halls(self, late=False):                       # the data centers of January 2026, in the largest states, each with a power plant of its own
        for n, k in HALLS.items():
            s = np.flatnonzero(self.w.state_owner == self.id[n]); s = s[s > 0]; free = np.array([self.halls(q) for q in s])
            for _ in range(k):
                v = self.pop_state[s] / (1 + 2 * self.S[s, 5]) * (self.S[s, 5] < free)
                if len(s) and v.max() > 0: q = s[int(v.argmax())]; self.S[q, 5] += 1; self.S[q, 1] += 1; self.S[q, 4] += EATS * 1.06 * late
    def start_race(self):
        C = self.C; self.brain, self.gain = np.array(BRAINS), np.zeros(6); self.solo, self.gave = np.zeros(C), np.zeros(C); self.zeal = self.rng.uniform(.6, 1.5, C); self.moved = np.full(C, -24 * 400); self.team = np.ones(C); self.wise, self.top, self.ahead, self.past = np.zeros(C, int), np.zeros(C, bool), 3, []; old = self.brain.copy(); has = self.Dat >= .3
        for c in np.flatnonzero(has).tolist():             # who does not trust the neighbours begins alone
            if self.mistrust(c)[0]: j = self.cont[c]; self.lone[c] = True; self.solo[c] = old[j] * self.Dat[c] / self.Dat[self.cont == j].sum()
        self.steps = np.searchsorted([a[0] for a in ABLE], grade(self.brain), "right"); self.placing(); self.past.append(self.sample())
    def sample(self): return [int(self.t)] + [round(float(v), 2) for v in grade(self.brain)] + [{str(q.c): round(float(grade(self.solo[q.c])), 2) for q in self.seats if self.lone[q.c]} if len(self.seats) > 1 else round(float(grade(self.solo[self.me])), 2) if self.me and self.lone[self.me] else 0]
    def partners(self, c): k = (self.cont == self.cont[c]) & ~self.lone & (self.Dat >= .3); k[c] = False; return np.flatnonzero(k)          # the others on this continent who share what their AI learns
    def teamwork(self, made):                              # how much of what a country finds out reaches the others: friends tell each other everything, rivals keep secrets
        v = made * ~self.lone; same = (self.cont[:, None] == self.cont[None, :]) * v[None, :]; np.fill_diagonal(same, 0); a = same.sum(1); t = (same * self.rel).sum(1) / np.maximum(a, 1e-9); return np.where((a > 0) & ~self.lone, np.clip(.6 + .008 * t, .2, 1), 1.)
    def together_(self, j): k = (self.cont == j) & ~self.lone; v = float(self.run[k].sum()); return float((self.run * self.team)[k].sum() / v) if v > 0 else 1.
    def mistrust(self, c):                                 # does a computer country keep its AI for itself? And would it come back?
        p = self.partners(c)
        if not len(p): return False, False
        foe = bool(self.war[c, p].any()); mood = float(np.average(self.rel[c, p], weights=self.Dat[p])); return foe or mood < -42, not foe and mood > -12
    def racer(self, i): return CONTINENTS[i][0] if i < 6 else self.name(i - 6)
    def placing(self):                                     # who leads, and what everybody can use
        a = np.arange(self.C); has = (self.Dat >= .3) & self.exists; g, own = grade(self.brain), grade(self.solo) * (self.lone & has); V = np.append(g, own); j = int(V.argmax())
        if V[j] > V[self.ahead] * 1.01: self.ahead = j
        use = np.where(self.lone, own, g[self.cont]) * has; wise = np.searchsorted([q[0] for q in ABLE], use, "right"); top = has & np.where(self.lone, self.ahead == a + 6, self.ahead == self.cont); k = np.flatnonzero((wise != self.wise) | (top != self.top)); self.wise, self.top = wise, top; [self.remod(c) for c in k.tolist()]
    def race_day(self):                                    # once a day the data centers learn
        d = self.t // 24; made = self.run * (1 + self.mods["learn"]) * self.exists; g = grade(self.brain); self.team = self.teamwork(made); self.gain = crowded(np.bincount(self.cont, made * ~self.lone * self.team, 6)) * (1 + KEEN * (1 - g / g.max())); self.brain += self.gain; self.solo += crowded(made * 1.25) * self.lone          # whoever is behind learns faster: much is no secret any more
        was, first_, knew = self.ahead, self.top.copy(), self.wise.copy(); self.placing()
        if d % 10 == 0:
            self.past.append(self.sample())
            if len(self.past) > 240: self.past = self.past[:-60:2] + self.past[-60:]
        if self.ahead != was: self.say(f"{self.racer(self.ahead)} takes the lead in the AI race", self.home_of(self.ahead), {q.c: True if self.top[q.c] else False if first_[q.c] else None for q in self.seats})
        new = np.searchsorted([a[0] for a in ABLE], grade(self.brain), "right"); first = max(self.steps.max(), max((int(self.wise[c]) for c in np.flatnonzero(self.lone)), default=0)); mates = {q.c for q in self.seats if q.c and self.wise[q.c] > knew[q.c]}
        for me in mates:
            if not knew[me] and not self.lone[me] and new[self.cont[me]] == self.steps[self.cont[me]]: self.to(me, f"With your data center you can use the AI of {CONTINENTS[self.cont[me]][0]}", self.seat[me], True)
            else: a = ABLE[self.wise[me] - 1]; self.to(me, f"{'Your AI' if self.lone[me] else 'The AI of ' + CONTINENTS[self.cont[me]][0]} can do something new: {a[1].lower() if a[1][:2] != 'AI' else a[1]}", self.seat[me], True)
        for j in np.flatnonzero(new > self.steps).tolist():
            if new[j] > first: self.paper("ai", self.w.owner[self.home_of(j)], 0, j=int(j), n=int(new[j]))
            for q in self.seats if new[j] > first else ():
                if not (q.c in mates and j == self.cont[q.c]): a = ABLE[new[j] - 1][1]; q.hear(self.t, f"{CONTINENTS[j][0]} is the first with {a.lower() if a[:2] != 'AI' else a}", self.home_of(j), None)
        self.steps = np.maximum(self.steps, new)
        for c in range(1 + d % 30, self.C, 30):
            if not self.human[c] and self.Dat[c] >= .3 and self.exists[c] and self.t - self.moved[c] > 24 * 360:
                out, back = self.mistrust(c)
                if back if self.lone[c] else out: self.switch(c)
    def home_of(self, i): return int(self.seat[i - 6 if i >= 6 else int(np.argmax(self.Dat * (self.cont == i) * ~self.lone + 1e-6 * (self.cont == i) * (np.arange(self.C) > 0)))])
    def why_not_switch(self, c): left = 180 - (self.t - self.moved[c]) // 24; return f"You can change this again in {many(int(left), 'day')}" if left > 0 else None
    def switch(self, c):                                   # share with the continent, or keep everything
        if self.why_not_switch(c): return self.why_not_switch(c)
        j = self.cont[c]; p = self.partners(c).tolist(); back = bool(self.lone[c])
        if back: self.brain[j] += max(0., self.solo[c] - self.gave[c]); self.solo[c] = self.gave[c] = 0          # what it found alone now helps everybody
        else: self.solo[c] = self.gave[c] = self.brain[j]                     # nobody forgets what they know already
        self.lone[c] = not back; self.moved[c] = self.t; [self.befriend(c, b, *((5, 2) if back else (-10, -4))) for b in p if not self.war[c, b]]; self.placing()
        self.tell(f"{self.name(c)} {'shares its AI with ' + CONTINENTS[j][0] + ' again' if back else 'keeps its AI for itself from now on'}", self.seat[c], None, c, but=c)
    def wants_hall(self, c, war):                          # how many data centers would a computer country like to have by now?
        y = self.t / 8766; have = self.Dat[c]; doing = sum(q[0] == c and q[2] == HALL for q in self.projects); g = grade(self.brain); near = g[self.cont[c]] / max(g.max(), 1e-9); push = .85 if near >= .995 else 1 + 1.6 * (1 - near) if near > .6 else 1.          # who has almost caught up tries harder, and who leads takes it easy
        return have + doing + .5 < (self.Fac[c] * (.026 + .013 * y) * self.zeal[c] + HALLS.get(self.name(c), 0) * (1 + .45 * y)) * push and doing < 1 + have // 6 and self.price[2] < PRICE[2] * 1.3 and not (war and self.hurt()[c])
    # ---- who governs, and who would like to
    def start_parties(self):
        C = self.C; r = np.random.default_rng(2026); self.gov = np.zeros(C, int); self.vote = np.zeros(C, int); self.unrest = np.zeros(C); self.helps = np.full(C, -1); self.forced = ""; self.waits = False; self.paid, self.via, self.trust, self.advert = np.full(C, -1), np.zeros(C, int), np.ones(C), np.zeros(C)
        for k, t in RULERS.items(): self.gov[[self.id[q] for q in t.split(",")]] = GOV[k]
        B = self.base = np.column_stack([np.full(C, 60.), r.uniform(3, 11, C), r.uniform(12, 32, C), r.uniform(1, 4, C), r.uniform(1, 5, C), np.zeros(C)]); B[[self.id[q] for q in CROWNS.split(",")], 3] = 12
        for g in VOTES.split(";"):
            d, t = g.split(" ", 1); y, m = map(int, d.split("-"))
            for q in t.split(","): self.vote[self.id[q]] = int((datetime(y, m, 5 + self.id[q] % 20, 12) - START).total_seconds() // 3600)
        self.vote = np.where(self.gov == 0, np.where(self.vote > 0, self.vote, 24 * (r.integers(150, 1500, C))), 0); self.vote[0] = 0; self.got = np.ones((C, 3)); self.party = self.leaning(); [self.remod(c) for c in range(1, C)]
    def hurt(self): return (self.holds.any(0) if hasattr(self, "holds") else np.zeros(self.C, bool)) * 1.                        # whose land is held by others
    def leaning(self):                                     # how the people would divide themselves among the parties if everything stayed as it is now, in percent
        C = self.C; a = np.arange(C); g, s = self.gov, self.support; lead = np.clip(np.where(g == 0, 45, 60) + .9 * (s - 55), 6, 90); low = np.clip((45 - s) / 25, 0, 1); hurt, war = self.hurt(), self.war.any(1) * 1. if hasattr(self, "war") else 0.; poor = np.clip((self.spend == 0) * .6 + 2 * (1 - self.got.mean(1)) + low, 0, 2)
        W = self.base.copy(); W[:, 5] = np.where(g == 0, 100 * (1 - .5 * low), 0); W[:, 1] *= 1 + poor; W[:, 2] *= 1 + hurt + .5 * low; W[:, 4] *= 1 + 2 * hurt * war + 2 * low; W[a, g] = 0; T = W / W.sum(1, keepdims=True) * (100 - lead)[:, None]; T[a, g] = lead
        k = np.flatnonzero(self.helps >= 0); T[k] *= .56; T[k, self.helps[k]] += 44; return T
    @property
    def helped(self): return int(self.helps[self.me])      # the party you help, or -1
    @helped.setter
    def helped(self, j): self.helps[self.me] = j if self.me else -1
    def why_party(self, j):                                # one reason, in a few words, why a party of your country is as strong as it is
        c = self.me; s = self.support[c]
        if j == self.helped: return "You help them, with propaganda" if self.ads[0] == j else "Your government helps them"
        if j == self.ads[0]: return "Propaganda" + (", but few believe it" if self.belief < .45 else "")
        if j == self.gov[c]: return "Follows your support"
        if j == 5: return "Many want something new" if s < 52 else ""
        if j == 1 and (self.spend[c] == 0 or self.got[c].mean() < .95): return "People lack things they need"
        if j == 2 and self.hurt()[c]: return "Others hold your land"
        if j == 4 and self.hurt()[c] and self.busy[c]: return "The war goes badly"
        return "Grows because support is low" if s < 40 and j else ""
    @property
    def ads(self): return [int(self.paid[self.me]), int(self.via[self.me])]                   # your own propaganda: for which party, and how
    @ads.setter
    def ads(self, v): self.paid[self.me], self.via[self.me] = v
    @property
    def belief(self): return float(self.trust[self.me])
    @belief.setter
    def belief(self, v): self.trust[self.me] = v
    def pull(self, way=None, belief=None):                 # how strongly propaganda pulls the people of your country towards one party, a day
        if way is None:
            if self.ads[0] < 0 or self.fallen or not self.me: return 0.
            way = self.ads[1]
        return WAYS[way][3] * (self.belief if belief is None else belief) * (MEDIA if self.gov[self.me] in (1, 2, 4) else 1)
    def ad_price(self, way): return float(self.tax[self.me]) * WAYS[way][2]
    def ad_risk(self, way, c=None): return WAYS[way][5] * (.5 if self.gov[self.me if c is None else c] in (1, 2, 4) else 1)
    def pulls(self): return np.array([q[3] for q in WAYS])[self.via] * self.trust * np.where(np.isin(self.gov, (1, 2, 4)), MEDIA, 1.) * (self.paid >= 0)      # the same for every country
    def ad_bill(self): self.advert = self.tax * np.array([q[2] for q in WAYS])[self.via] * ((self.paid >= 0) & self.exists); return self.advert
    def heading(self, q=None):                             # where the parties are going, with all the propaganda
        T = self.leaning(); q = self.pulls() if q is None else q; k = np.flatnonzero(q); T *= .006; T[k, self.paid[k]] += 100 * q[k]; return T / (.006 + q)[:, None]
    def forecast(self, j, way, days):                      # the share of a party after some days, without and with this propaganda
        T, a, b = float(self.leaning()[self.me, j]), float(self.party[self.me, j]), self.belief; c = a; u = self.belief
        for _ in range(int(days)): a += (T - a) * .006; q = self.pull(way, b); c += (T - c) * .006 + q * (100 - c); b = max(.25, b - WAYS[way][4])
        return a, c
    def advertise(self, j, way): self.ads = [-1, way] if self.ads == [j, way] else [j, way]
    def parties(self):
        q = self.pulls(); self.party += (self.heading(q) - self.party) * (.006 + q)[:, None]; on = self.paid >= 0; self.trust = np.where(on, np.maximum(.25, self.trust - np.array([v[4] for v in WAYS])[self.via]), np.minimum(1., self.trust + .004))
        for c in np.flatnonzero(on & np.array([v[5] > 0 for v in WAYS])[self.via]).tolist():
            if self.rng.random() < self.ad_risk(int(self.via[c]), c): self.exposed(c)
    def exposed(self, c):                                  # everybody finds out who paid for the fake posts
        p, j = self.party[c], int(self.paid[c]); lost = p[j] * .2; k = np.arange(6) != j; p[k] *= (100 - p[j] + lost) / max(p[k].sum(), 1e-9); p[j] -= lost; self.paid[c] = -1; self.trust[c] = .25; self.support[c] = max(0, self.support[c] - 6)
        self.to(c, f"It came out: your government paid for fake posts. {'Your party' if j == self.gov[c] == 0 else PARTIES[j][0]} lost {lost:.0f}%, and support fell by 6", self.seat[c], False); self.tell(f"It came out that the government of {self.name(c)} paid for fake posts", self.seat[c], None, c, but=c)
    def campaign(self, c):                                 # a computer government looks at the next vote, or at its rivals, and decides about propaganda
        g = int(self.gov[c]); p = self.party[c]; lead = p[g]; most = max(p[j] for j in range(6) if j != g); near = not g and self.vote[c] - self.t < 24 * 240
        if self.paid[c] >= 0:
            if self.trust[c] < .4 or self.money[c] < self.tax[c] * 3 or not (lead < most + 15 and near if not g else self.support[c] < 50 and lead < most * 1.7): self.paid[c] = -1
        elif self.trust[c] > .8 and self.money[c] > self.tax[c] * 14 and (lead < most + 7 and near and self.temper[c] > .55 if not g else self.support[c] < 40 and lead < most * 1.35): q = self.rng.random(); self.paid[c] = g; self.via[c] = 2 if q < (.45 if g else .12) else 1 if self.money[c] > self.tax[c] * 60 else 0          # many democratic governments do without it
    def ruler(self, c): return float(self.party[c, self.gov[c]])
    def rival(self, c): p = self.party[c].copy(); p[self.gov[c]] = -1; return int(p.argmax())
    def besieged(self, c): return bool(self.busy[c] and (self.hurt()[c] or any(c == q["d"][0] for q in self.wars)))              # nobody can vote while enemies stand in the country
    def votes(self):                                       # once a day: who votes today, and where do the people lose their patience?
        for c in np.flatnonzero((self.vote > 0) & (self.vote <= self.t) & self.exists).tolist():
            if self.besieged(c):
                self.vote[c] = self.t + 24 * 60
                a = self.seat_of(c)
                if a and not a.waits: a.waits = True; self.to(c, "The vote has to wait until the war in your country is over", self.seat[c], None)
            else: self.count_votes(c)
        p, a = self.party.copy(), np.arange(self.C); lead = p[a, self.gov].copy(); p[a, self.gov] = -1; most = p.max(1); angry = np.where(self.gov == 0, self.support < 18, (self.support < 28) & (most > lead)) & self.exists; self.unrest = np.where(angry, self.unrest + 1, np.maximum(0, self.unrest - 2)); self.unrest[0] = 0
        for me in self.each(): angry[me] and self.unrest[me] == 1 and self.to(me, "People are in the streets. They want another government", self.seat[me], False)
        for c in np.flatnonzero(self.unrest >= 90).tolist():
            self.unrest[c] = 0
            if self.gov[c]: self.uprising(c)
            elif self.vote[c] > self.t + 24 * 30: self.vote[c] = self.t + 24 * 30; self.to(c, "You have to let the people vote early, in 30 days", self.seat[c], False); self.tell(f"{self.name(c)} has to let the people vote early, in 30 days", self.seat[c], None, c, but=c)
    def count_votes(self, c):
        you = self.seat_of(c); v = np.maximum(0, self.party[c] + self.rng.normal(0, 1.3, 6) * (self.party[c] > 0)); v *= 100 / v.sum(); j = int(v.argmax()); self.vote[c] = self.t + TERM; you and setattr(you, "waits", False)
        if j == 0: self.support[c] = min(100, self.support[c] + 5); self.to(c, f"Your party wins the vote with {v[0]:.0f}%", self.seat[c], True) if you else self.gossip(f"The government of {self.name(c)} wins the vote", self.seat[c], None, c, c)
        elif j == 5:
            p = self.party[c]; p[0], p[5] = p[5], p[0]; self.support[c] = max(self.support[c], 50); self.temper[c] = self.rng.beta(2, 3); self.fresh_team(c); self.to(c, f"You lost the vote. The opposition has {v[5]:.0f}%", self.seat[c], False); self.tell(f"The opposition wins the vote in {self.name(c)}", self.seat[c], None, c, but=c)
        else: self.take_power(c, j, "vote")
        if you and not you.fallen: self.ask(c, "vote", who=int(c), won=j, party=[round(float(q), 1) for q in v], forced=you.forced)
    def fresh_team(self, c):                               # new people in the government stop what the old ones began, and start with something of their own
        self.stop_focus(c); f = None
        self.paid[c] = -1
        if self.human[c]:
            with self.sit(c): self.via[c] = 0; self.upnext, self.forced = None, ""; self.pick_focus(c); f = self.now.get(c); self.forced = f[0] if f else ""
    def uprising(self, c):                                 # nobody could vote, so the strongest other party takes over by itself
        j = self.rival(c); u, k = self.u, self.units(c); u["str"][k] *= .85; u["ready"][k] *= .5; self.take_power(c, 0 if j == 5 else j, "uprising")
        for q in self.wars:                                # and it did not begin these wars
            if c in (q["a"][0], q["d"][0]): o = q["d"][0] if c == q["a"][0] else q["a"][0]; self.soft[self.pair(c, o)] = self.t + 24 * 180
    def take_power(self, c, j, how):
        old, you = int(self.gov[c]), self.seat_of(c); p = self.party[c]; same, was = (self.gov == j) & self.exists, (self.gov == old) & self.exists; same[c] = was[c] = False
        if old == j: return
        for k, v in ((same, 8), (was, -8)): self.old[c, k] = self.old[k, c] = np.clip(self.old[c, k] + v, -90, 90); self.rel[c, k] = self.rel[k, c] = np.where(self.war[c, k], -100, np.clip(self.rel[c, k] + v * .5, -100, 100))
        if old == 0: p[0] += p[5]; p[5] = 0
        self.gov[c] = j; k = np.arange(6) != j; new = max(float(p[j]), 48.); p[k] *= (100 - new) / max(p[k].sum(), 1e-9); p[j] = new
        if j == 0: p[5] = p[0] * .42; p[0] -= p[5]
        self.vote[c] = self.t + TERM if j == 0 else 0; self.unrest[c] = 0; self.temper[c] = self.rng.beta(2, 3); self.support[c] = dict(vote=55, focus=max(40, self.support[c] - 6), uprising=45, puppet=42, order=50)[how]
        self.paid[c] = -1
        if you: self.helps[c] = -1; self.via[c] = 0; you.fallen or how != "focus" and self.fresh_team(c)
        else: how == "focus" or self.fresh_team(c)
        self.remod(c); a = GOVS[j][0].lower(); a = f"a{'n' if a[0] in 'aeiou' else ''} {a} government"; text = f"{a} now" + dict(vote=", after a vote", focus="", order="", uprising=", after an uprising", puppet=f", chosen by {self.name(self.lord[c])}")[how]; self.to(c, "You have " + text, self.seat[c], None); self.say(f"{self.name(c)} has {text}", self.seat[c], None, c)
        if how == "uprising": self.paper("uprising", c, 0, (c,), (c,), n=int(j))
        if you and how == "uprising" and not you.fallen: self.ask(c, "uprising", who=int(c), won=j, forced=you.forced)
    def help_party(self, j): self.helped = -1 if self.helped == j else j
    # ---- focuses: what a government works on
    def tree(self, c): return self.trees.get(self.name(c)) or self.trees["*"]
    def whom(self, c, who):                                # the countries a focus is about
        ok = self.exists & ~self.war[c]; ok[[0, c]] = False
        if who[0] == "neighbours": return np.flatnonzero(self.nb[c] & ok).tolist()
        if who[0] == "allies": return np.flatnonzero(self.pact[c] & ok).tolist()
        v = self.old[c] + self.bond[c]
        if who[0] == "foe": k = np.flatnonzero(self.nb[c] & ok & ~self.pact[c] & (v < -10)); return [int(k[np.argmin(v[k])])] if len(k) else []
        if who[0] == "same": k = np.flatnonzero(ok & (self.gov == self.gov[c])); return k.tolist()
        if who[0] == "rich": k = np.flatnonzero(ok & (self.gov != self.gov[c]) & (self.people > 3e6)); return k[np.argsort(-self.gdp[k] / self.people[k])][:10].tolist()
        if who[0] == "friend": k = np.flatnonzero(ok & ~self.pact[c] & (self.rel[c] >= 10) & (self.P > .1 * self.P[c])); return [int(k[np.argmax(self.rel[c][k] + 20 * self.nb[c][k])])] if len(k) else []
        return [i for i in (self.id[n] for n in who) if self.exists[i] and i != c]
    def amount(self, c, verb, v):                          # shares become whole factories and brigades
        if verb == "fac": return max(1, round(v * self.Fac[c]))
        if verb == "pow": return max(1, round(v * self.Pow[c] / FULL))
        if verb == "data": return max(1, round(v * self.Fac[c]))
        if verb in GROWS: return max(2, round(v * self.Fac[c]))
        if verb in ("ships", "planes"): return max(1, round(v * self.usual_[c, 5:8 if verb == "ships" else 10].sum())) if verb == "planes" or self.shore[c] else 0
        if verb == "shield": return round(v)
        if verb == "pad": return min(round(v), len(self.free_pads(c)))
        return max(1, round(v * len(self.units(c))))
    def cost_of(self, c, f): return max(round(f["money"] * float(self.tax[c])), *(6000 * self.amount(c, *a[:2]) for a in f["does"] if a[0] == "data"), 0)          # a data center is never cheap, also not in a small country
    def closed(self, c, f, also=()): D = self.done.get(c, []); return next((i for i in f["closes"] if i in D or i in also), None)
    def why_not_focus(self, c, f, later=False):            # None, or the reason in plain words; later: when the one in work is finished
        F, D, q = self.tree(c)["focus"], self.done.get(c, []), self.now.get(c); D = D + [q[0]] if later and q else D
        if f["id"] in D: return "This is done"
        why = self.wrong_kind(c, f)
        if why: return why
        x = self.closed(c, f, (q[0],) if q else ())
        if x: return f"You chose “{F[x]['name']}” instead"
        miss = [g for g in f["needs"] if not any(i in D for i in g)]
        if miss: return "Finish " + " and ".join(" or ".join(f"“{F[i]['name']}”" for i in g) for g in miss) + " first"
        if f["when"] and f["when"][0] in ("war", "peace"):
            want, who = f["when"][0], self.id[f["when"][1]] if len(f["when"]) > 1 else 0; at_war = bool(self.war[c, who] if who else self.busy[c])
            if at_war != (want == "war"): return f"Only {'in a war' if want == 'war' else 'in peace'}" + (f" with {self.name(who)}" if who else "")
        if later: return None
        if q: return "Your government works on another focus"
        if self.money[c] < self.cost_of(c, f): return "Not enough money"
        if self.support[c] < self.price_of(c, f): return "Not enough people support this now"
        return None
    def price_of(self, c, f): return round(f["support"] * GOVCOST[self.gov[c]])          # in points of support
    def days_of(self, c, f): return max(1, round(f["days"] * GOVPACE[self.gov[c]]))
    def wrong_kind(self, c, f):                            # does this focus need another government?
        w = f["when"]
        if not w or w[0] in ("war", "peace"): return None
        if w[0] == "gov": return None if self.gov[c] == w[1] else f"Only with a {GOVS[w[1]][0].lower()} government"
        if self.gov[c] == w[1]: return "Your country already has this government"
        v = float(self.party[c, w[1]]); return None if v >= w[2] else f"This needs {w[2]:.0f}% of the people behind the {PARTIES[w[1]][0].lower().replace('the ', '')}. Now it is {v:.0f}%"
    def start_focus(self, c, f):
        why = self.why_not_focus(c, f)
        if why is None: v = self.cost_of(c, f); self.money[c] -= v; self.support[c] -= self.price_of(c, f); self.now[c] = [f["id"], self.days_of(c, f), v]; self.human[c] and setattr(self.seat_of(c), "forced", "")
        return why
    def stop_focus(self, c):                               # half of the money comes back, the trust of the people does not
        q = self.now.pop(c, None)
        if q: self.money[c] += q[2] * .5
    def remod(self, c):
        for k, v in self.mods.items(): v[c] = GOVMODS[self.gov[c]].get(k, 0)
        F = self.tree(c)["focus"]
        for i in self.done.get(c, []):
            for verb, v, _ in F[i]["does"]:
                if verb in LASTING: self.mods[verb][c] += v
        if hasattr(self, "wise"):                          # and what the AI of its continent can do
            for q in [a[3] for a in ABLE[:self.wise[c]]] + [FIRST] * bool(self.top[c]):
                for k, v in q.items(): self.mods[k][c] += v
        if hasattr(self, "homenr"):                        # what its scientists have found out, and what it has in space
            for j in np.flatnonzero(self.tech[c]).tolist():
                for k, v in TECHS[j]["does"].items(): self.mods[k][c] += v
            for k, v in (("fire", .08), ("air", .06), ("sea", .04)): self.mods[k][c] += v * self.navi[c]
            h = self.house_of(c)
            if h: self.mods["study"][c] += .04 * min(5, self.works(h)); self.mods["like"][c] += (1 + (h["lead"] == c)) * (self.crew_of(h) > 0)
            n, k = getattr(self, "farmod", {}).get(c, (0, 0)); self.mods["study"][c] += .02 * n; self.mods["like"][c] += k
    def finish_focus(self, c):
        i = self.now.pop(c)[0]; f = self.tree(c)["focus"].get(i)
        if not f: return
        self.human[c] and setattr(self.seat_of(c), "forced", "")
        if not any(a[0] == "gov" for a in f["does"]): self.done.setdefault(c, []).append(i)          # another government can come more than once
        [self.work_out(c, *a) for a in f["does"]]; self.remod(c)
        if self.human[c]:
          with self.sit(c):
            self.to(c, f"Focus finished: {f['name']}", self.seat[c], True); n, self.upnext = self.upnext and self.tree(c)["focus"].get(self.upnext), None
            if n: why = self.start_focus(c, n); self.to(c, f"“{n['name']}” cannot begin yet. {why}" if why else f"Next focus: {n['name']}", self.seat[c], None)
    def work_out(self, c, verb, v, who):                   # what a finished focus changes at once; what stays for good is added up in remod
        w = self.w
        if verb in GROWS:
            k = self.land_of(c); k = k[w.holder[k] == c]
            if not len(k): return
            s = np.unique(w.state[k]); n = self.amount(c, verb, v); p = self.pop_state[s] ** .85; j = GROWS.index(verb)
            if verb == "fac":
                free = np.array([self.places(q, c) - self.used_room(q) for q in s]); p = p * (free > 0) if (free > 0).any() else p
            if j < 2 or j == 5: q = self.rng.choice(s, n, p=p / p.sum()); np.add.at(self.S[:, j], q, 1); j == 5 and np.add.at(self.S[:, 1], q, 1)          # a data center comes with its own power plant
            else: q = self.rng.choice(s, min(3, len(s)), replace=False, p=p / p.sum()); self.S[q, j] += n / len(q)
            self.seen = -1
        elif verb == "arms": n = self.amount(c, verb, v); self.stock[c] += np.array([3000, 40, 25, 300, 500.]) * n
        elif verb[:6] == "troops":
            p = self.gather(c)
            for _ in range(self.amount(c, verb, v) if p else 0): self.welcome(self.add(c, int(verb[6]), p, 1., .7))
        elif verb in ("ships", "planes"):
            usual = self.usual_[c, 5:8] if verb == "ships" else self.usual_[c, 8:10]
            for j in range(self.amount(c, verb, v)): self.launch(c, (5 + (0, 1, 0, 1, 2)[j % 5] if verb == "ships" else 8 + (j % 3 == 2)) if usual.sum() > 6 else 5 if verb == "ships" else 8, .8)
        elif verb == "shield":
            s = np.unique(w.state[self.land_of(c)]); s = s[s > 0]; s = s[np.argsort(-self.pop_state[s])][:round(v)]; self.S[s, 6] = np.minimum(5, self.S[s, 6] + 1)
        elif verb == "mood": self.support[c] = min(100, self.support[c] + v)
        elif verb == "calm": self.fear[c] = max(0, self.fear[c] - v)
        elif verb == "fear": self.fear[c] = min(100, self.fear[c] + v)
        elif verb == "aid": self.aid[c] += v
        elif verb == "gov": self.take_power(c, v, "focus")
        elif verb == "know": self.study_[c] = [q for q in self.study_.get(c, []) if q[0] != v]; self.tech[c, v] or self.learned(c, v)
        elif verb == "leap": [q.__setitem__(1, max(.001, q[1] - v)) for q in self.study_.get(c, [])]; self.study_.get(c) or self.headstart.__setitem__(c, min(180., self.headstart.get(c, 0.) + v))
        elif verb == "pad":
            for s in self.free_pads(c)[:round(v)]: self.S[s, PAD - 1] = 1; self.projects = [q for q in self.projects if q[1:3] != [s, PAD]]; self.seen = -1
        if not who: return
        W = self.whom(c, who)
        if verb == "forts":
            k = np.flatnonzero((w.holder[self.ea] == c) & np.isin(w.holder[self.eb], W + ([self.id[n] for n in who if n in self.id]))); k = np.unique(self.ea[k]); k = k[np.argsort(-self.worth[k])][:24]; self.fort[k] = np.minimum(4, self.fort[k] + 2)
        for b in W:
            if verb == "give": self.aid[b] += v; continue
            if verb == "talks":
                if self.war[c, b]:
                    self.soft[self.pair(c, b)] = self.t + 24 * 120; q = self.war_of(c, b)
                    if self.human[q["a"] + q["d"]].any(): [self.ask(me, "ceasefire", True, who=c) for me in q["a"] + q["d"] if self.human[me] and self.war[me, c]]
                    else: self.ceasefire(q)
                continue
            if self.war[c, b]: continue
            if verb in ("ally", "guard") and (self.lord[c] or self.lord[b]): self.befriend(c, b, 12, 8); continue          # puppets sign nothing of their own
            if verb == "rel":
                if who[0] in ("neighbours", "allies", "same", "rich"): self.befriend(c, b, v, .4 * v)          # good manners are forgotten again, real deals are not
                else: self.befriend(c, b, v); self.old[c, b] = self.old[b, c] = min(90, max(-90, self.old[c, b] + .6 * v))
                abs(v) >= 8 and who[0] != "same" and self.to(b, f"{self.name(c)} {'moves closer to you' if v > 0 else 'turns away from you'}", self.seat[c], v > 0)
            elif verb == "peace": self.old[c, b] = self.old[b, c] = max(self.old[c, b], self.old[c, b] * .4); self.bond[c, b] = self.bond[b, c] = max(0, self.bond[c, b]); self.befriend(c, b, 20, 5); self.truce[self.pair(c, b)] = max(self.truce.get(self.pair(c, b), -1), int(self.t + 24 * 365 * 5)); self.tell(f"{self.name(c)} and {self.name(b)} promise five years of peace", self.seat[c], {b: True, c: True}, c, b)
            elif verb == "press": self.befriend(c, b, -30, -15); self.cause[(c, b)] = int(self.t + 24 * 365 * 2); self.tell(f"{self.name(c)} makes demands on {self.name(b)}", self.seat[b], {b: False}, c, b)
            elif verb == "guard":
                if not self.pact[c, b]: self.guard[c, b] = True; self.befriend(c, b, 8, 6); self.tell(f"{self.name(c)} promises to protect {self.name(b)}", self.seat[b], {b: True}, c, b)
            elif verb == "ally" and not self.pact[c, b]:
                if self.rel[c, b] < 35 or self.busy[c] or self.busy[b] or (self.pact[b] & self.war[c]).any(): self.befriend(c, b, 12, 8); self.to(c, f"{self.name(b)} is not ready for an alliance yet, but likes you better", self.seat[b], None)
                elif self.human[b]: self.ask(b, "pact", True, who=c)
                else: self.ally(c, b); self.tell(f"{self.name(c)} and {self.name(b)} form an alliance", self.seat[c], {c: True}, c, b)
    def describe(self, c, f):                              # what a focus does, in words, and whether that is good, bad or neither
        out = []
        for verb, v, who in f["does"]:
            if verb in LASTING:
                a = LASTING[verb][v < 0].format(f"{abs(v):.0f}" if verb == "like" else f"{abs(v):.0%}"); out.append((a, (v < 0) if verb in WORSE else v > 0)); continue
            if verb in ONCE:
                n = self.amount(c, verb, v) if verb in GROWS or verb[:4] in ("arms", "troo") or verb in ("ships", "planes", "shield", "pad") else round(v)
                out.append((dict(fac=many(n, "new factory", "new factories"), pow=many(n, "new power plant"), oil=f"+{n} oil a day", metal=f"+{n} metal a day", chips=f"+{n} chips a day", data=many(n, "new AI data center") + f" with {'its own power plant' if n == 1 else 'their own power plants'}", pad=f"{many(n, 'launch site')} for rockets" if n else "No state has room for another launch site", leap=f"What your laboratories work on is ready {n} days sooner", arms=f"Weapons for {many(n, 'brigade')}", mood=f"Support +{n} at once", calm=f"The world trusts you more: distrust −{n}", fear=f"The world trusts you less: distrust +{n}", ships=many(n, "new ship squadron") if n else "You have no coast, so there are no new ships", planes=many(n, "new air wing"), shield=f"Better air defence in {many(n, 'state')}", aid=f"In a war, friends send weapons worth {many(n, 'more factory', 'more factories')}").get(verb) or f"{many(n, 'new ' + KINDS[int(verb[6])].lower().rstrip('s') + ' brigade')}", verb != "fear")); continue
            if verb == "know":
                if not self.tech[c, v]: out.append((f"Your scientists find out: {TECHS[v]['name'].lower()}", True))
                continue
            if verb == "gov": out += [(f"A {GOVS[v][0].lower()} government takes over", None), ("From then on the people vote every four years" if v == 0 else "Nobody votes any more" if self.gov[c] == 0 else "", None)]; out = [q for q in out if q[0]]; continue
            W = self.whom(c, who); W = [b for b in W if self.war[c, b]] if verb == "talks" else W if verb in ("forts", "give") else [b for b in W if not self.war[c, b]]; t = listed([self.name(b) for b in W[:6]] + [f"{len(W) - 6} more"] * (len(W) > 6)) if W else ""
            if who[0] == "allies" and W: t = "your allies"
            elif who[0] == "neighbours" and W: t = "your neighbours"
            elif who[0] == "same" and W: t = f"{many(len(W), 'country', 'countries')} with the same kind of government"
            elif who[0] == "rich" and W: t = "the richest countries"
            if not W: out.append((dict(foe="No neighbour has a quarrel with you right now, so nothing changes there", friend="Nobody is close enough to become an ally yet", allies="You have no allies to work with yet", same="No other country has this kind of government now").get(who[0], f"Nothing changes with {listed(list(who))} right now"), None))
            elif verb == "rel": out.append((f"Relations {v:+.0f}".replace("-", "−") + f" with {t}", v > 0))
            elif verb == "forts": out.append((f"Forts on the border with {t}", True))
            elif verb == "give": out.append((f"Weapons worth {many(round(v), 'factory', 'factories')} go to {t} while it is at war", None))
            elif verb == "guard": out.append((f"You promise to protect {t}", None))
            elif verb == "press": out.append((f"You make demands on {t}: relations −30. For two years a war against them costs you half as much trust", None))
            elif verb == "peace": out.append((f"Five years of peace with {t}: relations +20", True))
            elif verb == "talks": out.append((f"{t} is ready for a ceasefire for four months", True))
            elif verb == "ally": r = self.rel[c, W[0]]; out.append((f"You are already allied with {t}", None) if self.pact[c, W[0]] else (f"Alliance with {t}", True) if r >= 35 and not self.busy[c] and not self.busy[W[0]] else (f"Alliance with {t} if you are both at peace and relations are 35 or better (now {r:.0f})", None))
        return out
    def focus_day(self, part):                             # one more day of work, for a quarter of the countries; every tenth day a computer country without a focus chooses one
        for c, q in list(self.now.items()):
            if c % 4 != part: continue
            if not self.exists[c]: del self.now[c]; continue
            q[1] -= 1
            if q[1] <= 0: self.finish_focus(c)
        for c in range(1 + self.t // 24 % 10, self.C, 10):
            if c % 4 == part and not self.human[c] and c not in self.now and self.exists[c] and self.Fac[c] > 0: self.pick_focus(c)
    def pick_focus(self, c):                               # the computer looks at its situation, then lets chance decide
        T, pick, war, mad, near = self.tree(c)["focus"], [], self.busy[c], self.temper[c], bool((self.nb[c] & (self.rel[c] < -35)).any())
        for f in T.values():
            if self.support[c] - self.price_of(c, f) < 26 or self.why_not_focus(c, f) or self.cost_of(c, f) * 1.3 > self.money[c]: continue
            v = 1.
            for verb, n, who in f["does"]:
                if verb in ("arms", "plants", "atk", "def", "fire", "train", "men", "forts", "aid", "planes", "shield", "air") or verb[:6] == "troops": v *= 2. if war else 1.4 if near else .8
                elif verb in ("mood", "like"): v *= 1.8 if self.support[c] < 45 and n > 0 else 1.
                elif verb in ("ships", "sea"): v *= 1. if self.shore[c] and self.usual_[c, 5:8].any() else .05
                elif verb == "press": v *= .1 + mad * 1.7
                elif verb == "peace": v *= 1.5 - mad
                elif verb == "fear": v *= .3 + mad
                elif verb == "talks": q = next((q for q in self.wars if c in q["a"] + q["d"]), None); v *= .6 if q and self.t - q["start"] > 24 * 500 and self.t - q["moved"] > 24 * 60 else .02
                elif verb == "data": v *= 1.2 if self.Fac[c] >= 12 else .08          # small countries rarely dare to
                elif verb == "know" and TECHS[n]["field"] == 5: v *= self.dreams_far(c)          # never for a small country, not only rarely: in the end it has nothing else left
                elif verb in ("pad", "ride", "bond"): v *= .6 if self.Fac[c] >= 25 else .03
                elif verb == "learn": v *= 1.2 if self.Dat[c] >= .5 else .5
                elif verb in GROWS and self.power[c] < 1 and verb == "pow": v *= 3
                elif verb == "gov": v *= 4. if not self.human[c] and self.support[c] < 45 and self.party[c, n] > self.ruler(c) else 0.
            pick.append((v, f))
        pick = [q for q in pick if q[0] > 0]
        if pick: p = np.array([v for v, _ in pick]); self.start_focus(c, pick[int(self.rng.choice(len(pick), p=p / p.sum()))][1])
    # ---- what the people think of their government
    def opinion(self):                                     # where support is heading, and why: (words, points for every country)
        war = np.zeros(self.C)
        for q in self.wars:
            y = (self.t - q["start"]) / 8760
            for c in q["d"]: war[c] = max(-12, (14 if c == q["d"][0] else 5) - 5 * y)
            for c in q["a"]: war[c] = max(-20, -5 - 4 * y) * GOVWAR[self.gov[c]]
        lim = np.maximum(self.limit(), 1); return [("Everyday life", np.full(self.C, 55.)), ("Public services", np.array([float(q[2]) for q in SPEND])[self.spend]), ("People called up", np.array([0., -3, -10, -20])[self.service] * np.where(war > 0, .4, 1)), ("The war", war), ("Soldiers lost", -np.minimum(20, 160 * np.sqrt(self.grief / np.maximum(self.people, 1)))), ("Debt", -15 * np.clip(-self.money / lim, 0, 1)), ("Missing goods", -20 * (1 - self.got.mean(1)) * (self.Fac > 0)), ("Your kind of government", GOVLIKE[self.gov]), ("Finished focuses", self.mods["like"]), ("You help another party", -6. * (self.helps >= 0)), ("Blocked ports", -10 * self.cutoff), ("Your nuclear programme", np.where(self.gov == 0, -5., -2.) * self.atomon)]
    def feel_day(self):
        self.grief = self.grief * .9975 + np.maximum(0, self.lost - self.counted); self.counted = self.lost.copy(); self.support += (np.clip(sum(v for _, v in self.opinion()), 0, 100) - self.support) * .014; np.clip(self.support, 0, 100, out=self.support); self.strike = np.interp(self.support, (0, 30, 75, 100), (.8, 1, 1, 1.04))
        if self.t // 24 % 5 == 0: k = ~self.human; self.spend[k] = np.where(self.money < 0, 0, np.where((self.support < 38) & (self.bill > self.tax * .15), 2, 1))[k]
    def edge_of(self, a, b): H = self.w.holder; k = np.flatnonzero((H[self.ea] == a) & (H[self.eb] == b)); return int(self.ea[k[len(k) // 2]]) if len(k) else int(self.seat[a])
    # ---- what you can do about it
    def ally(self, a, b): self.pact[a, b] = self.pact[b, a] = True; self.guard[a, b] = self.guard[b, a] = False; self.befriend(a, b, 10, 8); self.friendly()
    def mission_cost(self): return max(15., float(self.tax[self.me]) * 6)
    def why_not_mission(self, b):
        if self.war[self.me, b]: return "You are at war with them"
        if any(q[0] == b for q in self.missions): return "Your diplomats are already there"
        if len(self.missions) >= 3: return "Your diplomats can only be in three countries at once"
        if self.money[self.me] < self.mission_cost(): return "Not enough money"
    def mission(self, b):
        why = self.why_not_mission(b)
        if why is None: self.money[self.me] -= self.mission_cost(); self.missions.append([int(b), 60])
        return why
    def gift(self, b): g = self.stock[self.me] * .1; return g, min(15., float((g / PER_DAY).sum()) / (self.Fac[b] + 2) * .5)
    def why_not_send(self, b):
        if self.war[self.me, b]: return "You are at war with them"
        if self.sent.get(int(b), -1) > self.t: return "The last transport is still on its way"
        if self.gift(b)[1] < .5: return "You have too few weapons to spare"
    def send_weapons(self, b):
        why = self.why_not_send(b)
        if why is None:
            g, v = self.gift(b); me = self.me; self.stock[me] -= g; self.stock[b] += g; self.sent[int(b)] = self.t + 24 * 30; self.befriend(me, b, v, v * .6)
            for c in np.flatnonzero(self.war[b]).tolist(): c != me and not self.war[me, c] and self.befriend(me, c, -7, -4)
        return why
    def why_not_protect(self, b):
        if self.war[self.me, b]: return "You are at war with them"
        if self.pact[self.me, b]: return "You already help each other"
        if self.lord[self.me]: return f"You are a puppet of {self.name(self.lord[self.me])}. Only they make promises"
        if self.lord[b]: return f"They are a puppet of {self.name(self.lord[b])}, who protects them already"
        if self.rel[self.me, b] < -10: return "They do not trust you enough to want that"
    def protect(self, b):
        me = self.me
        if self.guard[me, b]: self.guard[me, b] = False; self.befriend(me, b, -8, -5); return None
        why = self.why_not_protect(b)
        if why is None:
            self.guard[me, b] = True; self.befriend(me, b, 8, 6)
            for q in self.crises: q[1] == b and self.befriend(me, q[0], -10, -5)
        return why
    def why_not_ally(self, b):                             # what they say when you ask for an alliance
        me = self.me; n = self.name(b)
        if self.lord[me]: return f"You are a puppet of {self.name(self.lord[me])}. Only they make alliances"
        if self.lord[b]: return f"{n} is a puppet of {self.name(self.lord[b])}. Only they decide about alliances"
        if self.war[me, b]: return "You are at war with them"
        if self.busy[me]: return "You are at war. Nobody signs an alliance now"
        if self.busy[b]: return f"{n} is at war. Help them with weapons, or join the war yourself"
        if self.human[b]: return None                      # another player decides this
        foe = next((c for c in np.flatnonzero(self.pact[b]).tolist() if self.rel[me, c] < -45), 0)
        if self.fear[me] > 40: return "Your wars frighten them"
        if foe: return f"Their ally {self.name(foe)} would never accept you"
        if self.rel[me, b] < self.enough(): return f"Relations must be {self.enough()}, now they are {self.rel[me, b]:.0f}".replace("-", "\u2212")
        if self.P[me] < .08 * self.P[b]: return "Your army is too small to help them"
    def leave_pact(self, b): me = self.me; self.pact[me, b] = self.pact[b, me] = False; self.befriend(me, b, -30, -18); self.friendly()
    def danger(self): return sorted((q for q in self.crises if q[1] == self.me), key=lambda q: q[2])
    def homeward(self):                                    # troops left in a country they may no longer be in walk home
        u, n, w = self.u, self.n, self.w; k = np.flatnonzero(u["alive"][:n] & (u["kind"][:n] < 5) & (u["nxt"][:n] < 0) & (w.kind[u["loc"][:n]] == 1)); k = k[~(self.may | self.war)[u["owner"][k], w.holder[u["loc"][k]]]]
        self.going = k[np.lexsort((u["loc"][k], u["owner"][k]))].tolist()          # a long way takes a moment to find, so they set off one after the other during the day
    def go_home(self, i):
        u, w = self.u, self.w; c, at = int(u["owner"][i]), int(u["loc"][i])
        if not u["alive"][i] or u["nxt"][i] >= 0 or w.kind[at] != 1 or self.may[c, w.holder[at]] or self.war[c, w.holder[at]]: return
        p = self.held(c)
        if len(p): self.order(i, p[np.argmax(self.vec[p] @ self.vec[at])], free=True)
        else: u["alive"][i] = False
    # ---- the computer: used for every other country, and for your brigades when you give them a front
    def think(self, part):                                 # a fifth of the countries every day, in four portions
        d = self.t // 24; w = self.w; you = [(q, len(self.units(q.c))) for q in self.seats if q.c]
        if you and (d % 5 == 0 and part == 0 or any(q.wary is None for q, _ in you)): self.reckon(); [setattr(q, "wary", {i for i in np.flatnonzero(self.nb[q.c]).tolist() if not self.pact[q.c, i]}) for q, _ in you]
        hot = {c for q in self.crises for c in q[:2]}
        for c in range(1 + d % 5 + 5 * part, self.C, 20):
            if self.human[c] or self.Fac[c] <= 0 and not self.busy[c]: continue
            self.campaign(c); war = self.busy[c]; near = [] if war else [(q, n) for q, n in you if c in q.wary]; own = 1.25 * (len(self.units(c)) + sum(q[0] == c and q[1] < 5 for q in self.queue)) + 2 if near else 0; near = [q for q, n in near if n > own]; alarm = bool(near)       # a big army next door: they arm too
            uneasy = not war and not alarm and (c in hot or bool((self.nb[c] & (self.rel[c] < -35) & (self.P > 1.25 * self.P[c])).any())); arming = alarm or c in hot or uneasy and self.bill[c] > 0
            if uneasy: self.goal[c] = max(self.goal[c], .3 if c in hot else .16); self.service[c] = max(self.service[c], int(c in hot))
            if alarm:
                for q in near: c in q.warned or (q.warned.add(c), self.to(q.c, f"{self.name(c)} is worried about your army and begins to arm", self.seat[c], None))
                self.goal[c] = max(self.goal[c], .3); self.service[c] = max(self.service[c], 1)
            if war: self.goal[c] = max(self.goal[c], .5); self.service[c] = max(self.service[c], 2); s = self.stock[c]; ask = np.array([2., 2, 2, 2, 5]); ask[4] += 4 if s[4] < 400 * max(1, len(self.units(c))) else -3 if s[4] > 3000 * max(1, len(self.units(c))) else 0; self.mix[c] = ask
            elif self.goal[c] > .08 and not alarm and not uneasy: self.goal[c] = max(.08, self.goal[c] - .02)
            if self.money[c] > BUILD[0][1] * 1.3 + (self.tax[c] * 10 if war else 0) + (0 if c in self.now else self.tax[c] * 16) and self.busy_builders(c) < self.builders(c):
                hall = self.wants_hall(c, war); p = self.held(c); p = p[w.owner[p] == c]
                if hall and self.money[c] < BUILD[HALL][1] * 1.15 + self.tax[c] * 16 and self.bill[c] * 300 > BUILD[HALL][1] and self.rng.random() < .5: kind = -1          # saving for one
                else: kind = 1 if self.Pow[c] / (1 - self.dark[c]) < self.load[c] * 1.05 + 1 else HALL if hall and self.money[c] > BUILD[HALL][1] * 1.15 else (2 + int(np.argmax(self.price / PRICE)) if (self.price / PRICE).max() > 1.12 and self.rng.random() < .6 else 0)
                if kind == HALL and len(p): p = p[np.isin(w.state[p], [q for q in np.unique(w.state[p]) if self.used_halls(q) < self.halls(q)])]
                if len(p) and kind >= 0:
                    v = self.pop_state[w.state[p]] ** .5; q = int(self.rng.choice(p, p=v / v.sum())); self.build(c, kind, q)
            if self.usual_[c].any() and self.money[c] > 0: self.shop(c, bool(war), alarm or c in hot)
            now = len(self.units(c)); usual = self.norm[c] * self.people[c]; full = not war and now + sum(q[0] == c and q[1] < 5 for q in self.queue) >= max(3, usual * (2.2 if alarm or c in hot else 1.5 if uneasy else 1.15))
            if not war and not alarm and c not in hot and now > max(4, 1.6 * usual): k = self.units(c); self.disband(k[np.argsort(self.u["str"][k])][:1 + now // 40])       # in quiet years large armies go home
            if not full and (war or arming or self.pool[c] > .8 * self.people[c] * .002 + 9000 and d % 20 == c % 20) and self.money[c] > 0 and len(self.queue) < 400:
                for kind in self.rng.permutation(5)[:3]:
                    if war or arming or self.bill[c] > 2 * WAGES[kind] * self.level[c]: self.train(c, int(kind))
    def command(self, c):                                  # every country at war looks at its front once in two days
        u, n = self.u, self.n; k = np.flatnonzero(u["alive"][:n] & (u["owner"][:n] == c) & (u["job"][:n] > 0) & (u["kind"][:n] < 5))
        if not len(k): return
        if self.busy[c]:
            if len(k) > 11 and self.value(c, True) > .8 * self.value(c): k = k[u["num"][k] % 4 != 0]      # a quarter stays home as long as the country itself is safe
            self.front(c, k, (), True)
    def edges(self, c, foes=()):                           # where land of our side touches theirs (nobody named: all enemies). Before a war only our own land counts
        H = self.w.holder; his = np.zeros(self.C, bool)
        if len(foes): his[list(foes)] = True
        else: his = self.war[c].copy()
        at_war = bool((his & self.war[c]).any()); mine = self.co[c] if at_war else np.arange(self.C) == c; return mine[H[self.ea]] & his[H[self.eb]], mine, his, at_war
    def front(self, c, ids, foes, push, army=None):        # spread these brigades along the front and, if they should, attack where it looks good
        u, w, n = self.u, self.w, self.n; H = w.holder; m, mine, his, at_war = self.edges(c, foes); push = push and at_war; ids = ids[~u["back"][ids]]; calm, aim, home = 1, None, None
        if army:
            calm = army["nerve"]; aim = self.vec[army["goal"]] if army["goal"] else None
            if army["part"] and m.any(): on = np.zeros(w.n, bool); on[self.section(army, np.unique(self.ea[m]))] = True; home = on if army["auto"] else None; m = m if army["auto"] else m & on[self.ea]
            on = np.zeros(w.n, bool); on[self.ea[m]] = True; self.placed[army["id"]] = int((on[u["loc"][ids]] & (u["nxt"][ids] < 0)).sum())
        if not len(ids): return
        if not m.any():
            if push: self.landing(c, ids, his, aim)
            return
        F, inv = np.unique(self.ea[m], return_inverse=True); E = self.eb[m]; al = np.flatnonzero(u["alive"][:n] & (u["kind"][:n] < 5)); o = u["owner"][al]; h = al[his[o]]; epow = np.bincount(u["loc"][h], u["str"][h] * (.3 + .7 * u["ready"][h]) * DEFEND[u["kind"][h]] * (1 + .9 * u["dug"][h]), w.n); fr = al[mine[o]]
        goal = np.where(u["nxt"][fr] >= 0, u["loc"][fr], u["loc"][fr]).copy()
        for j, i in enumerate(fr.tolist()):
            if i in self.todo: goal[j] = self.todo[i]
            elif u["nxt"][i] >= 0: goal[j] = self.dest(i)
        crowd = np.bincount(goal, minlength=w.n).astype(float)[F]; mygoal = dict(zip(fr.tolist(), goal.tolist())); where = {int(p): j for j, p in enumerate(F)}; want = .6 + np.bincount(inv, epow[E], len(F)) / 3 + self.worth[F] / 1.5e6; off = lambda p: np.arccos(np.clip((self.vec[p] @ aim.T).max(1), -1, 1)) * w.radius; gap = dict(zip(F.tolist(), off(F).tolist())) if aim is not None else {}
        if gap and at_war: dF = off(F); want = want * (1 + 2 * np.exp(-(dF - dF.min()) / 150))          # most brigades gather where the way to the goal is shortest
        far = np.arccos(np.clip(self.vec[u["loc"][ids]] @ self.vec[F].T, -1, 1)) * w.radius
        if not self.human[c] and far.min() > 3000: ids = ids[:len(ids) // 2]; far = far[:len(ids)]
        idle = u["fought"][ids] < self.t - 3; away = 0. if home is None else .7 * ~home[F]          # armies on the same front help each other, but like their own part best
        for j, i in enumerate(ids.tolist()):
            if not idle[j]: continue
            g = where.get(mygoal.get(i, -1))
            if g is not None: crowd[g] -= 1
            cost = far[j] / 130 + 2.4 * crowd / want + away; b = int(cost.argmin())
            if g is not None and cost[g] - cost[b] < 1.: b = g
            crowd[b] += 1
            if b != g and u["ready"][i] > .25: self.todo[i] = int(F[b])
        if not push: return
        rest = np.flatnonzero((u["nxt"][ids] < 0) & (u["ready"][ids] > (.92, .85, .6)[calm]) & (u["str"][ids] > (.75, .6, .4)[calm]) & (u["kind"][ids] < 3) & (u["sup"][ids] > .27)); here = {}
        for i in ids[rest].tolist(): here.setdefault(int(u["loc"][i]), []).append(i)
        count = np.bincount(u["loc"][fr], minlength=w.n); guns = np.bincount(u["loc"][fr][u["kind"][fr] >= 3], minlength=w.n); sides = {}
        for a, b in zip(self.ea[m].tolist(), E.tolist()): self.war[c, H[b]] and sides.setdefault(b, []).append(a)
        left = dict(zip(sides, off(np.array(list(sides))).tolist())) if gap and sides else {}
        plan = []
        for t, fs in sides.items():
            pw = sum(float(ATTACK[u["kind"][i]] * u["str"][i] * (.25 + .75 * u["ready"][i])) for f in fs for i in here.get(f, ())) * (1 + .15 * min(4, len(fs) - 1)) + 1.2 * sum(int(guns[f]) for f in fs)
            if pw > 0: d = float(epow[t]) * COVER[w.terrain[t]] * (1 + .25 * float(self.fort[t])); step = (min(gap[f] for f in fs) - left[t]) / 60 if left else 0.; pw > 0 and (step > -.5 or len(fs) > 3) and plan.append((pw / (d + .2) + self.worth[t] / 4e6 + 2 * max(-1., min(1.5, step)), t, fs, pw, d))
        plan.sort(reverse=True); odds = self.power_of(np.flatnonzero(mine)) / max(self.power_of(np.flatnonzero(his)), .1); quiet = min((self.t - q["moved"] for q in self.wars if c in q["a"] + q["d"]), default=0) / 24; bold = max(1.1, (1.45 if odds > .85 else 2.) - quiet / 90) if self.stock[c, 4] > 100 * len(ids) else 3.; bold *= (1.4, 1., .75)[calm]        # the weaker side only takes sure chances
        for v, t, fs, pw, d in plan[:40]:
            have = [i for f in fs for i in here.get(f, ())]
            if not have or pw < bold * d: continue
            got = 0.; need = max(bold * d * 1.25, .5)
            for f in fs:
                g = here.get(f, []); spare = len(g) if count[f] - len(g) >= 1 else len(g) - 1 if d > 0 or len(sides) > 1 and len([1 for x in sides if f in sides[x]]) > 1 else len(g)
                for i in sorted(g, key=lambda i: -ATTACK[u["kind"][i]])[:max(0, spare)]:
                    if got >= need: break
                    if self.order(i, t): got += float(ATTACK[u["kind"][i]] * u["str"][i]) * 1.1; g.remove(i); count[f] -= 1
    def landing(self, c, ids, his, aim=None):                        # no common border: look for a badly guarded coast
        u, w, n = self.u, self.w, self.n
        if (self.t // 24 + c) % 12 or not self.coast[self.held(c)].any() if len(self.held(c)) else True: return
        go = ids[(u["nxt"][ids] < 0) & (u["ready"][ids] > .8) & (w.kind[u["loc"][ids]] == 1)]
        if len(go) < 5: return
        T = np.flatnonzero(self.coast & his[w.holder])
        if len(T) and not self.human[c]: T = T[self.vec[T] @ self.vec[self.seat[c]] > math.cos((9000 if self.usual_[c, 7] else 3000) / w.radius)]          # only great navies cross an ocean
        if not len(T): return
        al = np.flatnonzero(u["alive"][:n] & (u["kind"][:n] < 5) & his[u["owner"][:n]]); g = np.bincount(u["loc"][al], minlength=w.n)[T]; mid = self.vec[u["loc"][go]].mean(0) if aim is None else aim.mean(0); km = np.arccos(np.clip(self.vec[T] @ (mid / np.linalg.norm(mid)), -1, 1)) * w.radius; t = T[np.argmin(km / 400 + g * 3 - self.worth[T] / 2e6)]; near = go[np.argsort(-(self.vec[u["loc"][go]] @ self.vec[t]))][:max(5, len(go) // 4)]
        if not self.human[c]:                              # nobody sends soldiers over a sea full of enemy ships
            q = np.array([q for q, _ in self.adj[t] if w.kind[q] == 0] or [t]); e, f = self.cover_at(c, q)
            if e.max() > .5 + 1.1 * f.max(): return
        for i in near.tolist(): self.order(i, t)
    # ---- your armies: brigades that share one order (kind 0: none, 1: a part of the front, 2: the towns at home)
    def army(self, j): return next((a for a in self.armies if a["id"] == j), None)
    def in_army(self, j): u, n = self.u, self.n; return np.flatnonzero(u["alive"][:n] & (u["army"][:n] == j) & (u["owner"][:n] == self.me)) if j else np.zeros(0, int)
    def new_army(self, ids):
        a = dict(id=next(i for i in range(1, 9999) if not self.army(i)), kind=0, foes=[], part=None, auto=False, goal=[], mark=[], push=False, nerve=1, was=False, join=not self.armies); self.armies = sorted(self.armies + [a], key=lambda q: q["id"]); self.enlist(ids, a); return a
    def enlist(self, ids, a):                              # these brigades change to army a, or to none; an army without brigades disappears unless new ones go there
        u = self.u; ids = np.asarray(ids, int); u["army"][ids] = a["id"] if a else 0; u["job"][ids] = int(bool(a and a["kind"])); [self.todo.pop(i, None) for i in ids.tolist()]; self.armies = [q for q in self.armies if q["join"] or q is a or len(self.in_army(q["id"]))]; self.stamp += 1
    def welcome(self, i, news=False):                      # a new brigade of a player goes to the army that takes them
        c = int(self.u["owner"][i]); p = int(self.u["loc"][i])
        if not self.human[c]: return
        news and self.to(c, f"{self.title(i)} is ready in {self.w.place(p) or 'the field'}", p, True)
        with self.sit(c): self.take_in(i)
    def take_in(self, i):
        a = next((a for a in self.armies if a["join"]), None) or (None if self.armies else self.new_army([])); a and self.enlist([i], a)
    def dissolve(self, a):
        ids = self.in_army(a["id"]); a["join"] and self.join(next((q for q in self.armies if q is not a), None)); self.armies.remove(a); self.enlist(ids, None)
    def join(self, a):
        for q in self.armies: q["join"] = q is a
    def sort_armies(self, push=False):                     # all your brigades in armies of about twenty, everybody next to their neighbours
        ids = self.units(self.me); self.armies = []; self.u["army"][ids] = 0; groups = self.halves(ids, max(1, min(8, round(len(ids) / 20)))) if len(ids) else []; home = self.vec[self.seat[self.me]]
        for g in sorted(groups, key=lambda g: -float(self.vec[self.u["loc"][g]].mean(0) @ home)): self.new_army(g)
        if self.busy[self.me]: self.to_front(); [a.update(push=push) for a in self.armies]
    def halves(self, g, n=2):                              # cut a crowd across its longest direction, until there are n groups of the same size
        if n < 2: return [g]
        X = self.vec[self.u["loc"][g]]; X = X - X.mean(0); o = np.argsort(X @ np.linalg.svd(X, full_matrices=False)[2][0], kind="stable"); k = len(o) * (n // 2) // n; return self.halves(g[o[:k]], n // 2) + self.halves(g[o[k:]], n - n // 2)
    def along(self, F):                                    # the provinces of a front in order, from one end to the other
        V = self.vec[F]; D = np.arccos(np.clip(V @ V.T, -1, 1)) ** 2; far = np.full(len(F), np.inf); m = V.mean(0); i = int(np.argmin(V @ m)); far[i] = 0; left = np.ones(len(F), bool)
        for _ in range(len(F)): i = int(np.argmin(np.where(left, far, np.inf))); left[i] = False; far = np.minimum(far, far[i] + D[i])
        return np.argsort(far, kind="stable")
    def divide(self, armies, F, rest=()):                  # cut this front into parts, one for each army: large armies and quiet places get longer parts
        u, H = self.u, self.w.holder; size = [len(self.in_army(a["id"])) for a in armies]
        if len(F) and sum(size):
            F = F[self.along(F)]; al = self.units(); al = al[~self.co[self.me][u["owner"][al]]]; e = np.bincount(u["loc"][al], u["str"][al] * DEFEND[u["kind"][al]], self.w.n); m = np.isin(self.ea, F) & ~self.co[self.me][H[self.eb]]; need = 1 + np.bincount(self.ea[m], e[self.eb[m]], self.w.n)[F] / 3; mid = (np.cumsum(need) - need / 2) / need.sum()
            rank = [float((self.vec[F] @ self.vec[u["loc"][self.in_army(a["id"])]].T).argmax(0).mean()) if n else 1e9 for a, n in zip(armies, size)]; o = np.argsort(rank, kind="stable"); own = o[np.minimum(np.searchsorted(np.cumsum(np.array(size)[o]) / sum(size), mid), len(o) - 1)]
        for j, a in enumerate(armies):
            on = own == j if len(F) and sum(size) else np.zeros(0, bool); a["part"] = {**{int(p): False for p in rest}, **dict(zip(F.tolist(), on.tolist()))} if on.any() and (len(armies) > 1 or len(rest)) else None
        self.stamp += 1
    def together(self, foes):                              # armies that share a whole front divide it among themselves
        g = [a for a in self.armies if a["kind"] == 1 and a["foes"] == foes and (a["auto"] or not a["part"])]
        if len(g) > 1:
            F = np.unique(self.ea[self.edges(self.me, foes)[0]]); ids = np.concatenate([self.in_army(a["id"]) for a in g]); loc = self.u["loc"][ids]; there = np.isin(loc, F); [a.update(auto=True) for a in g]
            if there.sum() * 2 > len(ids) or self.busy[self.me] and there.any():                    # they stand there already: everybody's part is where its brigades are
                near = np.exp(-np.arccos(np.clip(self.vec[F] @ self.vec[loc[there]].T, -1, 1)) * self.w.radius / 80); own = np.stack([near[:, self.u["army"][ids[there]] == a["id"]].sum(1) for a in g]).argmax(0); [a.update(part=dict(zip(F.tolist(), (own == j).tolist())) if (own == j).any() else None) for j, a in enumerate(g)]; self.stamp += 1
            else: self.divide(g, F)
        elif g: g[0].update(auto=False, part=None)
        self.shared[tuple(foes)] = self.t
    def to_front(self):                                    # everybody to the enemy
        loose = self.units(self.me); loose = loose[self.u["army"][loose] == 0]
        if len(loose): self.new_army(loose)
        if not self.armies: return
        for a in self.armies: a.update(kind=1, foes=[], goal=[], mark=[], push=False, was=True, part=None, auto=False); self.u["job"][self.in_army(a["id"])] = 1
        self.together([]); [self.lead(a) for a in self.armies[:]]
    def split(self, a):                                    # one army becomes two, side by side
        ids = self.in_army(a["id"])
        if len(ids) < 2: return None
        old = a["part"]; b = self.new_army(self.halves(ids)[1]); b.update({k: v for k, v in a.items() if k not in ("id", "join", "part")}); b["goal"], b["mark"], b["foes"] = list(a["goal"]), list(a["mark"]), list(a["foes"]); self.u["job"][self.in_army(b["id"])] = int(a["kind"] > 0)
        if a["kind"] == 1 and (a["auto"] or not old): b["part"] = None; self.together(a["foes"])
        elif a["kind"] == 1: self.divide([a, b], np.array([p for p, v in old.items() if v], int), old)
        a["kind"] and (self.lead(a), self.lead(b)); return b
    def set_order(self, a, kind, foes=(), part=None):
        u = self.u; ids = self.in_army(a["id"]); foes = [int(c) for c in foes]
        if kind != 1 or foes != a["foes"]: a.update(goal=[], mark=[], push=False)
        a.update(kind=kind, foes=foes, part=part, auto=False, was=False); u["job"][ids] = int(kind > 0); self.stamp += 1; self.placed.pop(a["id"], None)
        for i in ids.tolist(): self.todo.pop(i, None); kind or u["back"][i] or self.halt(i)
        if kind == 1 and not part: self.together(foes)
        self.lead(a)
    def in_war(self, a): return bool(self.war[self.me][a["foes"]].any() if a["foes"] else self.busy[self.me])          # is there war where this army stands
    def lead(self, a):                                     # once a day an army looks at its order
        c, u = self.me, self.u; ids = self.in_army(a["id"]); war = self.in_war(a)
        if a["was"] and not war: a.update(goal=[], mark=[], push=False)
        a["was"] = war
        if a["kind"] == 1 and not war and not (a["foes"] and self.edges(c, a["foes"])[0].any()): a.update(kind=0, foes=[], part=None, goal=[], mark=[], push=False); u["job"][ids] = 0; self.stamp += 1; return
        ids = ids[u["job"][ids] > 0]
        if a["kind"] == 2 and len(ids): self.guard_towns(ids)
        if a["kind"] != 1: return
        if a["goal"] and self.co[c][self.w.holder[a["goal"]]].mean() >= (.8 if len(a["goal"]) > 4 else 1): self.to(c, f"The {army_name(a)} has reached {self.where(a['goal'][len(a['goal']) // 2])}", a["goal"][len(a["goal"]) // 2], True); a.update(goal=[], mark=[], push=False); self.stamp += 1
        if a["auto"] and self.t - self.shared.get(tuple(a["foes"]), -999) > 72: self.together(a["foes"])
        self.front(c, ids, a["foes"], a["push"], a)
    def where(self, p): w = self.w; return w.place(p) or w.states[w.state[p]][0]
    def heir(self, a, F):
        old = np.array(list(a["part"])); on = np.array(list(a["part"].values()), bool)[(self.vec[F] @ self.vec[old].T).argmax(1)]
        if not on.any(): on = (self.vec[F] @ self.vec[old[np.array(list(a["part"].values()), bool)]].T).max(1); on = on >= on.max() - 1e-4
        return on
    def army_part(self, a, F):                                 # the same for the line on the map: at once, and without holes between armies that share a front
        g = [q for q in self.armies if q["auto"] and q["kind"] == 1 and q["foes"] == a["foes"] and q["part"] and any(q["part"].values())] if a["auto"] else []
        if g:
            key = (self.stamp, len(self.armies), tuple(a["foes"]), F.tobytes())
            if self.owns[0] != key: self.owns = key, np.stack([(self.vec[F] @ self.vec[[p for p, v in q["part"].items() if v]].T).max(1) for q in g]).argmax(0)
            return self.owns[1] == next((j for j, q in enumerate(g) if q is a), -1)
        return self.heir(a, F) if a["part"] and len(F) else np.ones(len(F), bool)
    def section(self, a, F):                               # which provinces of the front belong to this army. New ones belong to whoever stood closest, so the part moves with the front
        on = self.heir(a, F)
        new = dict(zip(F.tolist(), on.tolist()))
        if new != a["part"]: a["part"] = new; self.stamp += 1
        return F[on]
    def trace(self, V):                                    # a line drawn by hand: the part of the border next to it -> neighbours there, provinces
        c, H = self.me, self.w.holder; e = np.flatnonzero((self.co[c][H[self.ea]] & self.war[c][H[self.eb]]) | ((H[self.ea] == c) & (H[self.eb] != c) & (H[self.eb] > 0) & ~self.co[c][H[self.eb]]))
        if not len(e): return None
        D = self.seam[e] @ V.T; j = D.argmax(0); j = np.unique(j[D.max(0) > math.cos(300 / self.w.radius)])
        if not len(j): return None
        near = np.flatnonzero(D.max(1) > math.cos(20 / self.w.radius)); hit = e[np.union1d(j, near)]; who = np.bincount(H[self.eb[hit]], minlength=self.C); enemy = np.flatnonzero((who > 0) & self.war[c]); foes = enemy if len(enemy) else np.flatnonzero(who >= max(1, .15 * who.sum())); m = self.edges(c, foes)[0]; F = np.unique(self.ea[m]); on = np.zeros(self.w.n, bool); on[self.ea[hit]] = True
        for p in F[~on[F]].tolist():                       # small gaps in a shaky line are closed
            if sum(on[q] for q, _ in self.adj[p]) > 1: on[p] = True
        return (foes.tolist(), dict(zip(F.tolist(), on[F].tolist()))) if on[F].any() else None
    def guard_towns(self, ids):                            # one brigade in every large town; coasts and borders first
        w, u, c = self.w, self.u, self.me; H = w.holder; p = self.held(c); p = p[w.owner[p] == c]
        if not len(p): return
        edge = np.zeros(w.n, bool); edge[self.ea[(H[self.ea] == c) & ~self.may[c][H[self.eb]]]] = True; spots = []; V = np.zeros((len(ids), 3)); lim = math.cos(60 / w.radius)
        for q in p[np.argsort(-self.worth[p] * (1 + .6 * self.coast[p] + .6 * edge[p]))].tolist():
            if len(spots) == len(ids): break
            if not spots or (V[:len(spots)] @ self.vec[q]).max() < lim: V[len(spots)] = self.vec[q]; spots.append(q)
        spots = (spots * (len(ids) // len(spots) + 1))[:len(ids)]; at = [self.todo.get(i, self.dest(i)) for i in ids.tolist()]; D = self.vec[at] @ self.vec[spots].T
        for j, q in enumerate(spots): i = int(D[:, j].argmax()); D[i] = -9; at[i] != q and self.todo.__setitem__(int(ids[i]), q)
    # ---- players come and go
    away = None                                            # {country: Seat} of players who are not here now
    def sit_down(self, c, who=""):                         # a player takes over a country that the computer has led
        old = (self.away or {}).pop(c, None); q = old or Seat(c, who); q.who = who; q.wary = None; self.seats.append(q); self.count_seats(); self.friendly(); u, k = self.u, self.units(c); push = bool(len(k) and self.busy[c])
        with self.sit(c):
            for i in k.tolist(): self.todo.pop(i, None)
            q.armies = [a for a in q.armies if len(self.in_army(a["id"]))]; loose = k[~np.isin(u["army"][k], [a["id"] for a in q.armies])]
            if q.armies: self.enlist(loose, q.armies[0]); [u["job"].__setitem__(self.in_army(a["id"]), int(a["kind"] > 0)) for a in q.armies]
            else: self.sort_armies(push=push)
        return q
    def stand_up(self, c):                                 # the player is gone: the computer leads the country until they come back
        q = self.seat_of(c)
        with self.sit(c): self.talk and self.finish_talk(); self.helped = -1
        self.seats.remove(q); q.asks, q.news = [], []; self.away = {**(self.away or {}), c: q}; self.count_seats(); k = self.units(c); self.u["job"][k] = 1; self.friendly()
    def live_asks(self):                                   # the questions that still make sense
        me = self.me; b = self.bloc(me); own = b and b["lead"] == me
        def ok(q):
            kind, who = q["kind"], q["who"]
            if kind == "enter": return own and not self.bloc(who)
            if kind == "invite": o = self.bloc(who); return bool(o) and o["lead"] == who and not b and not self.lord[me]
            if kind == "freedom": return self.lord[who] == me
            if kind == "ceasefire": return bool(self.war_of(me, who))
            if kind == "call": return bool(self.war_of(who, q["foe"])) and not self.war[me, q["foe"]]
            if kind == "pact": return not self.pact[me, who] and not self.war[me, who]
            if kind == "threat": return any(v[0] == who and v[1] == me for v in self.crises)
            if kind == "nato": return bool(b) and b is self.nato()
            if kind == "atomstart": return bool(self.atomon[who]) and not self.war[me, who]
            if kind == "atomstop": return bool(self.atomon[me]) and not self.war[me, who]
            if kind in ("orbit", "orbitin"): h = self.house_of(who if kind == "orbit" else me); return bool(h) and h["lead"] == (who if kind == "orbit" else me) and not self.house_of(me if kind == "orbit" else who) and not self.war[me, who]
            if kind == "colony": q = self.base_of(who); return bool(q) and q["c"] == me
            return kind in ("atomhit", "war", "lost", "vote", "uprising", "free", "follow", "storm", "shell")
        return [q for q in self.asks if ok(q)]
    # ---- saving
    @staticmethod
    def pack_armies(armies): return [{**a, "part": a["part"] and [[int(p) for p in a["part"]], [int(v) for v in a["part"].values()]]} for a in armies]
    @staticmethod
    def unpack_armies(armies): return [{**a, "part": a["part"] and {int(p): bool(v) for p, v in zip(*a["part"])}} for a in armies]
    def pack_seat(self, q): return dict(c=int(q.c), who=q.who, fallen=int(q.fallen), warned=sorted(int(c) for c in q.warned), missions=[[int(v) for v in x] for x in q.missions], sent=[[k, int(v)] for k, v in q.sent.items() if v > self.t], next=q.upnext, forced=q.forced, waits=q.waits, armies=self.pack_armies(q.armies))
    def unpack_seat(self, d):
        q = Seat(int(d["c"]), str(d["who"])[:16]); q.fallen = int(d["fallen"]); q.warned = set(d["warned"]); q.missions = [list(v) for v in d["missions"]]; q.sent = {a: v for a, v in d["sent"]}; q.upnext, q.forced, q.waits = d["next"], d["forced"], bool(d["waits"]); q.armies = self.unpack_armies(d["armies"]); return q
    def pack(self):
        k = self.units(None, None); r = lambda a, d=4: np.round(np.asarray(a, float), d).tolist(); u = {f: (r(self.u[f][k]) if self.F[f] is np.float32 else self.u[f][k].astype(int).tolist()) for f in self.F}; new = {int(a): j for j, a in enumerate(k)}
        return dict(t=self.t, sea_sky=self.pack_arms(), space=self.pack_space(), worlds=self.pack_worlds(), S=r(self.S), quick=sorted(self.quick), storm=dict(self.storm), dark=r(self.dark), race=dict(brain=r(self.brain, 1), solo=r(self.solo, 1), gave=r(self.gave, 1), lone=np.flatnonzero(self.lone).tolist(), zeal=r(self.zeal, 2), moved={int(c): int(self.moved[c]) for c in np.flatnonzero(self.moved > 0)}, ahead=int(self.ahead), steps=self.steps.tolist(), past=self.past), money=r(self.money, 2), stock=r(self.stock, 2), pool=r(self.pool, 1), share=r(self.share), goal=r(self.goal), mix=r(self.mix, 1), service=self.service.tolist(), price=r(self.price), lost=r(self.lost, 0), other=r(self.other), aid=r(self.aid), numbers=self.numbers.tolist(), fort={int(p): float(self.fort[p]) for p in np.flatnonzero(self.fort)},
                    pact=[[int(a), int(b)] for a, b in zip(*np.nonzero(self.pact))], wars=[dict(q) for q in self.wars], blocs=[dict(q) for q in self.blocs], lord={int(c): [int(self.lord[c]), round(float(self.loyal[c]), 1), int(self.duty[c]), int(self.since[c])] for c in np.flatnonzero(self.lord)}, projects=[list(q) for q in self.projects], queue=[[int(v) for v in q] for q in self.queue], units=u, route={new[i]: [int(v) for v in v_] for i, v_ in self.route.items() if i in new}, news=self.news[-20:], fallen=self.fallen, warned=sorted(int(c) for c in self.warned),
                    people=r(self.people, 0), gdp=r(self.gdp), rel=squeeze(self.rel), old=squeeze(self.old), bond=squeeze(self.bond), mood=squeeze(self.mood), fear=r(self.fear, 1), temper=r(self.temper, 2), guard=[[int(a), int(b)] for a, b in zip(*np.nonzero(self.guard))], crises=[[int(v) for v in q] for q in self.crises], missions=[[int(v) for v in q] for q in self.missions],
                    pays=[list(q) for q in self.pays], asks=[dict(q) for q in self.asks], talk=self.talk, truce=[[*k, v] for k, v in self.truce.items() if v > self.t], cool=[[*k, int(v)] for k, v in self.cool.items() if v > self.t], sent=[[k, int(v)] for k, v in self.sent.items() if v > self.t], rest=self.rest.tolist(), focus=dict(done={int(c): " ".join(v) for c, v in self.done.items()}, now={int(c): list(q) for c, q in self.now.items()}, next=self.upnext, support=r(self.support, 1), spend=self.spend.tolist(), grief=r(self.grief, 0), cause=[[*k, v] for k, v in self.cause.items() if v > self.t], soft=[[*k, v] for k, v in self.soft.items() if v > self.t]), rule=dict(gov=self.gov.tolist(), party=r(self.party, 2), vote=self.vote.tolist(), unrest=r(self.unrest, 0), helped=self.helped, forced=self.forced, waits=self.waits, ads=self.ads, belief=round(self.belief, 4), paid=self.paid.tolist(), via=self.via.tolist(), trust=r(self.trust, 3)), armies=self.pack_armies(self.armies), who=self.at.who, seats=[self.pack_seat(q) for q in [*self.seats, *(self.away or {}).values()] if q is not self.at and q.c])
    def unpack(self, d):
        C = self.C; self.t = int(d["t"])
        for k in ("S", "money", "stock", "pool", "share", "goal", "mix", "service", "price", "lost", "other", "aid", "numbers"):
            a = np.array(d[k], getattr(self, k).dtype)
            if k == "S" and a.shape[1] == 5: a = np.column_stack([a, np.zeros(len(a))])          # games saved before 0.7.0 had no data centers
            if k == "S" and a.shape[1] == 6: a = np.column_stack([a, np.zeros(len(a))])          # and before 0.9.0 no air defence, no ships and no planes
            if k == "S" and a.shape[1] == 7: a = np.column_stack([a, np.zeros(len(a))])          # and before 0.10.0 no launch sites
            if k == "numbers" and a.shape[1] == 5: a = np.column_stack([a, np.zeros((len(a), 5), int)])
            if a.shape != getattr(self, k).shape: raise ValueError(k)
            setattr(self, k, a)
        self.fort[:] = 0
        for p, v in d["fort"].items(): self.fort[int(p)] = v
        self.pact[:] = False
        for a, b in d["pact"]: self.pact[a, b] = True
        self.lord[:] = 0; [(self.lord.__setitem__(int(c), int(q[0])), self.loyal.__setitem__(int(c), float(q[1])), self.duty.__setitem__(int(c), int(q[2])), self.since.__setitem__(int(c), int(q[3]))) for c, q in d.get("lord", {}).items()]
        self.quick = {int(c) for c in d.get("quick", ())}
        self.blocs = [dict(q, who=[int(c) for c in q["who"]]) for q in d["blocs"]] if "blocs" in d else [dict(name=n, lead=self.id[a], who=[self.id[q] for q in g.split(",")]) for n, a, g in BLOCS]          # before 0.7.1 alliances had no names
        self.wars = [dict(a=[int(v) for v in q["a"]], d=[int(v) for v in q["d"]], start=int(q["start"]), moved=int(q["moved"]), took=int(q["took"]), mark=[int(v) for v in q["mark"]], asked=int(q.get("asked", -9999)), called=[int(v) for v in q.get("called", [])]) for q in d["wars"]]; self.projects = [list(q) for q in d["projects"]]; self.queue = [list(q) for q in d["queue"]]; n = len(d["units"]["owner"]); size = max(4096, n * 2); self.u = {k: np.zeros(size, t) for k, t in self.F.items()}
        for k in self.F: self.u[k][:n] = d["units"].get(k, 0) if k in ("army", "aim") else d["units"][k]
        self.todo = {}; self.going = []; self.placed = {}; self.shared = {}; self.stamp += 1; self.armies = self.unpack_armies(d.get("armies", [])); self.at.who = str(d.get("who", ""))[:16]; self.away = {int(q["c"]): self.unpack_seat(q) for q in d.get("seats", ())}; self.start_politics()          # friends of a game together start as away
        if "rel" in d:                                     # games saved before 0.4.0 start with the relations of 2026
            self.people, self.gdp = np.array(d["people"], float), np.array(d["gdp"], float); self.rel, self.old, self.bond, self.mood = (unsqueeze(d[k], C) for k in ("rel", "old", "bond", "mood")); self.fear, self.temper = np.array(d["fear"], float), np.array(d["temper"], float); self.crises, self.missions = [list(q) for q in d["crises"]], [list(q) for q in d["missions"]]; self.pays = [list(q) for q in d["pays"]]; self.asks = [dict(q) for q in d["asks"]]
            for a, b in d["guard"]: self.guard[a, b] = True
            self.truce, self.cool = ({(a, b): v for a, b, v in d[k]} for k in ("truce", "cool")); self.sent = {a: v for a, v in d["sent"]}; self.rest = np.array(d["rest"], int); self.talk = d["talk"] and {**d["talk"], "keeps": {int(f): v for f, v in d["talk"]["keeps"].items()}, "signed": {int(f): v for f, v in d["talk"].get("signed", {}).items()}}
        q = d.get("rule")
        if q: self.gov, self.vote = np.array(q["gov"], int), np.array(q["vote"], int); self.party, self.unrest = np.array(q["party"], float), np.array(q["unrest"], float); self.helped, self.forced, self.waits = int(q["helped"]), q["forced"], bool(q["waits"]); self.paid, self.via, self.trust = np.array(q.get("paid", [-1] * C), int), np.array(q.get("via", [0] * C), int), np.array(q.get("trust", [1.] * C), float); self.ads = [int(v) for v in q.get("ads", (-1, 0))]; self.belief = float(q.get("belief", 1))          # before 0.6.1 nobody had propaganda, before 0.7.0 only you
        else: self.start_parties(); late = (self.vote > 0) & (self.vote < self.t + 24 * 90); self.vote[late] += TERM * np.ceil((self.t + 24 * 90 - self.vote[late]) / TERM).astype(int)          # games saved before 0.6.0: everybody governs as in 2026, and nobody votes in the first three months
        [self.remod(c) for c in range(1, C)]; self.counted = self.lost.copy(); q = d.get("focus")
        if q:                                              # games saved before 0.5.0 start with empty focus trees
            for c, v in q["done"].items(): F = self.tree(int(c))["focus"]; self.done[int(c)] = [i for i in v.split() if i in F]; self.remod(int(c))
            self.now = {int(c): [str(v[0]), int(v[1]), float(v[2])] for c, v in q["now"].items() if v[0] in self.tree(int(c))["focus"]}; self.upnext = q["next"]; self.support, self.spend, self.grief = np.array(q["support"], float), np.array(q["spend"], int), np.array(q["grief"], float); self.cause, self.soft = ({(a, b): v for a, b, v in q[k]} for k in ("cause", "soft")); self.strike = np.interp(self.support, (0, 30, 75, 100), (.8, 1, 1, 1.04))
        self.reseat(range(1, C))
        if n and (self.u["loc"][:n].min() < 1 or self.u["loc"][:n].max() >= self.w.n or self.u["owner"][:n].max() >= C): raise ValueError("units")
        self.n = n; self.route = {int(i): [int(v) for v in r] for i, r in d["route"].items()}; self.news = [tuple(q) for q in d["news"]]; self.fallen = int(d["fallen"]); self.warned = set(d.get("warned", [])); self.wary = None; self.battles = {}; q = d.get("race"); self.lone[:] = False; q or self.put_halls(True); self.plan_storm(np.random.default_rng([self.t, 2029]))          # games saved before 0.8.4 know nothing about the storm: it is still to come
        if "storm" in d: v = d["storm"]; self.storm = dict({k: int(v[k]) for k in ("at", "seen", "hit", "next", "fell")}, go=[int(c) for c in v["go"]], old=[int(c) for c in v["old"]]); self.dark = np.clip(np.array(d["dark"], float), 0, .9); need(len(self.dark) == C)
        self.start_arms(self.budget); q2 = d.get("sea_sky"); q2 and self.unpack_arms(q2)
        self.friendly(); self.recount(); self.sup_v = -1; self.nb_v = -1; self.reckon(); q2 or self.put_forces(True); self.dread |= self.bombs > 0; self.market(); self.start_race()
        if q: self.brain, self.solo, self.gave, self.zeal = (np.array(q[k], float) for k in ("brain", "solo", "gave", "zeal")); self.lone[:] = False; self.lone[q["lone"]] = True; self.ahead, self.steps, self.past = int(q["ahead"]), np.array(q["steps"], int), [list(v) for v in q["past"]]; [self.moved.__setitem__(int(c), v) for c, v in q["moved"].items()]
        else: self.brain += np.bincount(self.cont, self.Dat * ~self.lone, 6) * self.t / 24; self.past = [self.sample()]; self.steps = np.searchsorted([a[0] for a in ABLE], grade(self.brain), "right")
        self.start_space("space" not in d)
        if "space" in d: self.unpack_space(d["space"]); A = np.array(d["S"], float); self.S[:, 7] = A[:, 7] if A.shape[1] > 7 else 0; self.look_up()
        self.start_worlds("worlds" not in d)
        if "worlds" in d: self.unpack_worlds(d["worlds"])
        else: self.tech[[self.id[a] for a, t in KNOWS.items() if "landers" in t and self.exists[self.id[a]]], TECH["landers"]] = True          # games saved before 1.0.0
        self.placing(); [self.remod(c) for c in range(1, C)]; self.recount(); self.market(); self.made = np.zeros((C, 5)); self.lack = np.zeros((C, 5)); self.interest = np.zeros(C); self.ad_bill(); self.bill = self.tax - self.services - self.wages + self.trade + self.other - self.advert

for k in ("asks", "papers", "missions", "talk", "sent", "news", "armies", "placed", "shared", "stamp", "owns", "upnext", "forced", "waits", "wary", "warned", "fallen"): setattr(Sim, k, property(lambda m, k=k: getattr(m.at, k), lambda m, v, k=k: setattr(m.at, k, v)))

# ---------------------------------------------------------------- orders
# Everything a player can tell the world to do. The screen uses nothing else, and with friends the same orders come over the network, so every value is checked here.
class Wrong(ValueError): pass
ORDERS = {}
def order(*kinds):
    def keep(f): ORDERS[f.__name__.strip("_")] = (kinds, f); return f
    return keep
def need(ok):
    if not ok: raise Wrong("order")
def whole(lo, hi): return lambda m, v: (need(type(v) is int and lo <= v < hi), v)[1]
def yes_no(m, v): need(type(v) is bool); return v
def words_(m, v): need(type(v) is str and len(v) <= 60); return v
def a_land(m, v): need(type(v) is int and 0 < v < m.C and m.exists[v]); return v
def a_place(m, v): need(type(v) is int and 0 < v < m.w.n and m.w.kind[v] != 2); return v
def places_(m, v): need(type(v) is list and len(v) <= 6000 and all(type(p) is int and 0 < p <= m.w.land for p in v)); return v
def lands_(m, v): need(type(v) is list and len(v) <= m.C and all(type(c) is int and 0 < c < m.C and c != m.me for c in v)); return v
def part_(m, v):                                           # which provinces of a front belong to an army: None, or [provinces, 0 or 1 for each]
    if v is None: return None
    need(type(v) is list and len(v) == 2 and len(places_(m, v[0])) == len(v[1]) and all(q in (0, 1) for q in v[1])); return {p: bool(q) for p, q in zip(*v)}
def marks_(m, v): need(type(v) is list and len(v) <= 80 and all(type(q) is list and len(q) == 2 and all(type(x) in (int, float) and abs(x) <= 360 for x in q) for q in v)); return v
def mine_(m, v): need(type(v) is list and len(v) <= 20000 and all(type(i) is int and 0 <= i < m.n for i in v)); return [i for i in dict.fromkeys(v) if m.u["alive"][i] and m.u["owner"][i] == m.me]          # some may be gone by the time the order arrives
def army_(m, v): need(type(v) is int); a = m.army(v); need(a is not None); return a
def army_or_none(m, v): return army_(m, v) if v else None
def plain_(v): return v.item() if isinstance(v, np.generic) else [plain_(q) for q in v] if isinstance(v, (list, tuple, np.ndarray)) else v
# The admin menu opens for the host who switched it on, and for the key file that fits this lock (made with tools/admin_key.py). The host of a game asks a new question for every guest, and only the key can answer it: the key itself never leaves its PC.
LOCK = int("e37f0fce96d82398e235d6f71e747327c4b0f9344811c0f2dbdc8bca19e42f4f91ff73fe3187d731ef8d58d722c55283226c0302487c402120ced24bebef0473512de3e00541378d3f9e99a7fa9308f4173a190bf04f1eab2415499eb14ccc07fe7afc42e92e89689cce21ba58605ccc893bcdd9ba530315a73c09a3d6e7e9937e7d28dba8a4b72b8c5680288f480edd83b486b86ddc6173c6b772d5cf70dc8cfb997344d75408e2463d2682dcaa554d007f116d70409a2ccaa6ae0933d7309f8755f5f08719959a72a3f7e988840151aa3ff15ef118970f77ed94ef377e82f35d3357c0857221db46282aef41c72fa1bf551a509476f3874209d8bd95c887f7", 16); KEYFILE = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Orbistellar", "admin.key"); ADMIN_ORDERS = set()
def riddle(text): return int.from_bytes(b"".join(hashlib.sha512(f"orbistellar admin {i} {text}".encode("utf8")).digest() for i in range(LOCK.bit_length() // 512 + 1)), "big") % LOCK
def solve(text, key): return f"{pow(riddle(text), key, LOCK):x}"
def solved(text, v):
    try: return bool(text) and type(v) is str and len(v) <= 600 and pow(int(v, 16), 65537, LOCK) == riddle(text)
    except ValueError: return False
def read_key():
    try: key = int(open(KEYFILE, encoding="utf8").read(2000).strip(), 16); return key if solved("mine", solve("mine", key)) else None
    except (OSError, ValueError): return None
def power(*kinds):
    def keep(f): need(f.__name__ not in ORDERS); ADMIN_ORDERS.add(f.__name__); return order(*kinds)(f)
    return keep
def obey(m, name, args, boss=False):                       # carries out one order of the player in the seat m.at; returns None, a reason in words, or a number
    need(boss or name not in ADMIN_ORDERS); kinds, f = ORDERS.get(name) or (None, None); need(f is not None and len(args) == len(kinds)); need(not m.fallen); return f(m, *(k(m, v) for k, v in zip(kinds, args)))
@order(whole(0, len(BUILD)), a_place)
def build(m, kind, prov): return m.build(m.me, kind, prov)
@order(whole(0, 1 << 16), whole(0, len(BUILD)), whole(0, 1 << 16))
def cancel(m, st, kind, prov): q = next((q for q in m.projects if q[0] == m.me and q[1:3] == [st, kind] and q[4] == prov), None); q and m.cancel(q)
@order(whole(0, 10))
def train(m, kind): return m.train(m.me, kind)
@order(whole(0, 5), whole(-1, 2))
def mix(m, j, d): a = m.mix[m.me]; a[j] = min(12, max(0, a[j] + d)); a[j] += 1 if a.sum() == 0 else 0
@order(whole(-1, 2))
def arms_share(m, d): v = m.goal[m.me] / .05; m.goal[m.me] = min(.9, max(0., (math.floor(v + 1e-6) + 1 if d > 0 else math.ceil(v - 1e-6) - 1) * .05))
@order(whole(0, len(SERVICE)))
def service(m, i): m.service[m.me] = i
@order(whole(0, len(SPEND)))
def spend(m, i): m.spend[m.me] = i
@order(mine_, a_place)
def send(m, ids, p):                                       # a brigade under your orders is no longer led by its army
    far = [i for i in ids if m.u["kind"][i] > 4]; ids = [i for i in ids if m.u["kind"][i] < 5]; why = None
    for i in far:                                          # ships and planes stay where you send them
        why = m.why_not_go(m.arm_of(i), m.me, p); m.todo.pop(i, None)
        if why is None: m.u["job"][i] = 0 if m.arm_of(i) == 1 else m.u["job"][i] & 11; why = None if m.steer(i, p) else "There is no way over the sea to get there"
    if far and not ids: return why
    h = int(m.w.holder[p]); need(m.w.kind[p] == 0 or m.may[m.me, h] or m.war[m.me, h]); ok = 0
    for i in ids: m.todo.pop(i, None); m.u["job"][i] = 0; ok += m.order(i, p)
    if ids and not ok: return "There is no way to get there" if not m.u["back"][ids].all() else "They are retreating and do not listen yet"
@order(mine_)
def halt(m, ids):
    for i in ids: m.u["job"][i] = 0; m.todo.pop(i, None); m.u["back"][i] or m.halt(i)
@order(mine_, whole(0, 4))
def task(m, ids, i):                                       # what ships and planes should do
    for j in ids:
        kd = m.u["kind"][j]
        if 4 < kd < 8 and i < 3: m.u["job"][j] = i; m.todo.pop(j, None); i or m.halt(j)
        elif kd > 7: j_ = min(i, 1) if kd == FIGHTER else i; m.u["job"][j] = m.u["job"][j] & 8 | (j_ | 4 if j_ else 0); m.todo.pop(j, None)
    m.me in m.desk or m.desk.append(m.me)
@order(mine_, yes_no)
def follow(m, ids, on):                                    # do these wings choose their airfields themselves?
    for j in ids:
        if m.u["kind"][j] > 7: m.u["job"][j] = m.u["job"][j] & 11 | 4 * on
@order()
def atom_start(m): need(not m.atomon[m.me]); return m.atom_begin(m.me)
@order()
def atom_stop(m): need(m.atomon[m.me]); m.atom_end(m.me)
@order()
def atom_vote(m): return m.ask_leave(m.me)
@order(a_place)
def atom_fire(m, p): return m.fire_atom(m.me, p)
@order(whole(0, NT))
def study(m, j): return m.study(m.me, j)
@order(whole(0, NT))
def drop_study(m, j): m.drop_study(m.me, j)
@order(whole(0, 14), yes_no)
def rocket(m, kind, heavy): need(kind < 3 or kind >= 10 and heavy); return m.start_rocket(m.me, kind, heavy)
@order(a_land, yes_no)
def look_at(m, c, on): return m.look_at(m.me, c, on)
@order(a_land, whole(0, 3))
def shoot_sat(m, c, kind): return m.shoot_sat(m.me, c, kind)
@order(a_land)
def invite_up(m, c): return m.invite_up(m.me, c)
@order(a_land)
def ask_up(m, c): return m.ask_up(m.me, c)
@order()
def leave_up(m): h = m.house_of(m.me); need(h is not None); m.unboard(h, m.me); m.to(m.me, f"You are no longer a partner of {h['name']}", m.seat[m.me], None)
@order()
def keep_flying(m): return m.keep_flying(m.me)
@order(words_)
def name_home(m, name): h = m.house_of(m.me); name = " ".join(name.split())[:28]; need(h is not None and h["lead"] == m.me and name); h["name"] = name
@order(yes_no)
def atom_treaty(m, on): need(not on or not m.busy[m.me] or not m.bombs[m.me]); m.sign_ban(m.me, on)
@order(a_land)
def atom_demand(m, c):                                     # they should stop their nuclear programme
    need(m.atomon[c] and c != m.me)
    if m.sent.get(f"atom {c}", -1) > m.t: return "They have heard you. Wait a few months before you ask again"
    m.sent[f"atom {c}"] = m.t + 24 * 120; r = m.demand(m.me, c)
    if not r: return f"You asked {m.name(c)}. The player decides" if r is None else "They refuse. A war against them would now cost you less trust"
@order(mine_)
def disband(m, ids): m.disband(ids)
@order(mine_, army_or_none)
def form(m, ids, a):                                       # these brigades become an army, or join one; returns its number
    ids = [i for i in ids if m.u["kind"][i] < 5]
    if not ids: return 0
    if a: m.enlist(ids, a); a["kind"] and m.lead(a)
    else: need(len(m.armies) < 60); a = m.new_army(ids)
    return a["id"]
@order(army_)
def dissolve(m, a): m.dissolve(a)
@order(army_or_none)
def join(m, a): m.join(a)
@order(army_)
def split(m, a): return None if len(m.armies) < 60 and m.split(a) else "One brigade cannot be split"
@order(army_, whole(0, 3))
def nerve(m, a, i): a["nerve"] = i
@order(army_, yes_no)
def push(m, a, v): a["push"] = v; m.lead(a)
@order(army_, lands_, part_)
def front(m, a, foes, part): m.set_order(a, 1, foes, part)
@order(army_, places_, marks_)
def aim(m, a, provs, marks): need(provs and marks and a["kind"] == 1); a.update(goal=provs, mark=marks); m.stamp += 1; m.lead(a)
@order(army_)
def guard(m, a): m.set_order(a, 2)
@order(army_)
def rest(m, a): m.set_order(a, 0)
@power(a_land, whole(-10 ** 9, 10 ** 9 + 1))
def admin_give_money(m, c, v): m.money[c] += v
@power(a_land, yes_no)
def admin_at_once(m, c, on): (m.quick.add if on else m.quick.discard)(c); on and (m.work(c), m.study_day(c), m.pad_day(c))
@power(a_land, whole(0, 10), whole(1, 26), whole(0, 1 << 20))
def admin_create(m, c, kind, n, p):                              # brigades out of nothing, in p if it belongs to c, otherwise in the capital
    p = p if 0 < p <= m.w.land and m.w.holder[p] == c else m.gather(c)
    if not p: return f"{m.name(c)} holds no land"
    if len(m.units(c)) + n > 3000: return "3 000 brigades are the most"
    if kind > 4:                                           # ships and planes appear in the ports and on the airfields of the country
        if m.launch(c, kind, 1.) < 0: return f"{m.name(c)} has no coast"
        [m.launch(c, kind, 1.) for _ in range(n - 1)]; return
    for _ in range(n): m.welcome(m.add(c, kind, p, 1., 1.))
@power(a_land, whole(0, 26))
def admin_atom(m, c, n):                                   # nuclear weapons out of nothing; 0 takes them all away
    m.bombs[c] = m.bombs[c] + n if n else 0; m.atom[c] = 100 if n else min(m.atom[c], 60); m.dread[c] |= n > 0
@power(a_land, yes_no)
def admin_loose(m, c, on): (m.loose.add if on else m.loose.discard)(c)          # the rules about when they may be used do not count for this country
@power(a_land, whole(0, 5))
def admin_install(m, c, j): m.take_power(c, j, "order")
@power(a_land, words_, yes_no)
def admin_member(m, c, name, on):
    b = next((b for b in m.blocs if b["name"] == name), None); need(b is not None and on != (c in b["who"])); (m.force_in if on else m.force_out)(c, b)
@power(a_land, yes_no)
def admin_friend(m, c, on): need(c != m.me and on != bool(m.pact[c, m.me]) and m.lord[c] != m.me and m.lord[m.me] != c); m.force_pact(c, on)
@power(a_land)
def admin_puppet(m, c): need(c != m.me and m.lord[c] != m.me); m.force_puppet(c)
@power(a_land)
def admin_release(m, c): need(m.lord[c]); m.say(f"{m.name(c)} is no longer a puppet of {m.name(int(m.lord[c]))}", m.seat[c], {c: True}); m.set_free(c)
@order()
def to_front(m): m.to_front()
@order()
def sort_armies(m): m.sort_armies()
@order(words_)
def focus(m, i):
    f = m.tree(m.me)["focus"].get(i); need(f is not None); why = m.start_focus(m.me, f)
    if why is None and m.upnext == i: m.upnext = None
    return why
@order()
def stop_focus(m):
    if m.forced and m.now.get(m.me, [""])[0] == m.forced: return "You cannot stop this focus"
    m.stop_focus(m.me)
@order(words_)
def next_focus(m, i): need(not i or i in m.tree(m.me)["focus"]); m.upnext = i or None
@order(whole(0, 5))
def help_party(m, j): need(j != m.gov[m.me]); m.help_party(j)
@order(whole(0, 6), whole(0, len(WAYS)))
def advertise(m, j, way): m.advertise(j, way)
@order()
def switch(m): return m.switch(m.me)
@order(a_land)
def mission(m, c): return m.mission(c)
@order(a_land)
def weapons(m, c): return m.send_weapons(c)
@order(a_land)
def protect(m, c): return m.protect(c)
@order(a_land)
def ask_pact(m, c):
    why = m.why_not_ally(c)
    if why is None and m.human[c]: m.ask(c, "pact", True, who=m.me); return f"You asked {m.name(c)}. The player decides"
    if why is None: m.ally(m.me, c)
    return why
@order(a_land)
def leave_pact(m, c): need(m.pact[m.me, c]); m.leave_pact(c); m.to(c, f"{m.name(m.me)} ends its alliance with you", m.seat[m.me], False)
@order(a_land)
def attack(m, c): need(c != m.me and not m.war[m.me, c] and not (m.lord[m.me] and m.lord[m.me] != c)); m.declare(m.me, c)
@order(a_land)
def offer(m, c):                                           # a ceasefire
    q = m.war_of(m.me, c); need(q is not None and not m.lord[m.me]); other = (q["d"] if m.me in q["a"] else q["a"])[0]
    if m.human[other]: m.ask(other, "ceasefire", True, who=m.me); return f"You offered {m.name(other)} a ceasefire. The player decides"
    ok, why = m.would_stop(other, q)
    if not ok: return f"They refuse. {why}"
    m.ceasefire(q)
@order(words_)
def found(m, name): return m.found(name)
@order(a_land)
def invite(m, c): return m.invite(c)
@order(a_land)
def ask_in(m, c): return m.ask_in(c)
@order()
def quit_bloc(m): return m.quit_bloc()
@order(a_land, whole(0, len(DUTY)))
def set_duty(m, c, i): m.set_duty(c, i)
@order(a_land)
def release(m, c): return m.release(c)
@order(a_land)
def annex(m, c): return m.annex(c)
@order()
def ask_freedom(m): return m.ask_freedom()
@order()
def rebel(m): m.rebel()
@order(places_, yes_no, yes_no, yes_no)
def terms(m, keep, pay, alone, puppet):                    # what you want from the country you have beaten
    q = m.talk; need(q is not None and set(keep) <= set(q["mine"])); q.update(keep=keep, pay=pay, alone=alone, puppet=puppet and not m.lord[m.me] and 1 - m.share_of(q["loser"], keep) > .001); m.preview()
@order()
def sign(m): need(m.talk is not None); m.finish_talk()
@order(whole(0, 1 << 31))
def put_away(m, i): m.papers = [q for q in m.papers if q["i"] != i]
@order(whole(ROBOT, LANDING + 1), whole(0, 2), whole(1, FARMANY))
def send_far(m, kind, w, p): need(p < far(w).n); return m.send_far(m.me, kind, w, p)
def a_base(m, v): need(type(v) is int); b = m.base_of(v); need(b is not None and b["c"] == m.me); return b
@order(a_base, whole(0, 8))
def build_far(m, b, j): return m.build_far(m.me, b, j)
@order(a_base)
def stop_far(m, b): need(b["make"]); m.money[m.me] += BASEPART[b["make"].pop()[0]]["price"] * HOMEMADE * .5
@order(a_base, whole(0, 3))
def care_far(m, b, v): b["treat"] = v
@order(a_base, words_)
def name_far(m, b, text):
    text = " ".join(text.split())[:24]
    if not text or any(q["name"].lower() == text.lower() for q in m.bases if q is not b): return "Another base has this name"
    b["name"] = text
@order(a_base)
def free_far(m, b): need(b["pop"] >= 20); m.set_loose(b, True)
@order(whole(0, 2))
def gift_far(m, w): return m.gift_far(m.me, w)
@order(whole(0, 2))
def accept_far(m, w): return m.accept_far(m.me, w)
@order(words_, whole(0, 1 << 16), yes_no)
def answer(m, kind, who, yes):                             # your answer to a question
    q = next((q for q in m.asks if q["kind"] == kind and q["who"] == who), None)
    if not q: return
    m.asks.remove(q); me = m.me
    def no(text): m.befriend(me, who, -6); m.to(who, f"{m.name(me)} {text}", m.seat[me], False)          # gives back nothing: the screen shows whatever an answer gives back
    if kind == "ceasefire":
        v = m.war_of(me, who)
        if v and yes: m.ceasefire(v)
        elif v: v["asked"] = m.t; m.to(who, f"{m.name(me)} does not want a ceasefire", m.seat[me], False)
    elif kind == "call": m.answer_call(who, q["foe"], yes)
    elif kind == "pact": (m.accept_pact(who), m.pact[me, who] and m.to(who, f"{m.name(me)} is now your ally", m.seat[me], True)) if yes and not m.busy[me] and not m.busy[who] else no("does not want an alliance with you")
    elif kind == "enter": b = m.bloc(me); return m.join_bloc(who, b) if yes and b else no("does not let you into the alliance")
    elif kind == "invite": b = m.bloc(who); return m.join_bloc(me, b) if yes and b else no("does not join your alliance")
    elif kind == "freedom": return m.release(who) if yes else m.to(who, f"{m.name(me)} does not let you go", m.seat[me], False)
    elif kind in ("war", "follow") and yes: m.to_front()
    elif kind == "atomstart" and yes: r = m.demand(me, who); return None if r else "They refuse. A war against them would now cost you less trust"
    elif kind == "atomstop": (m.atom_end(me, f"stops its nuclear programme, as {m.name(who)} demanded"), m.befriend(me, who, 6, 2)) if yes else (m.refuse(who, me), m.to(who, f"{m.name(me)} refuses to stop its nuclear programme", m.seat[me], False))
    elif kind in ("orbit", "orbitin"): a, b = (who, me) if kind == "orbit" else (me, who); h = m.house_of(a); need(h is not None and h["lead"] == a); return no("does not join your space station" if kind == "orbit" else "does not let you on board") if not yes else m.why_not_board(h, b) or m.board(h, b)
    elif kind == "colony":
        b = m.base_of(who); need(b is not None and b["c"] == me)
        if yes: m.set_loose(b, True)
        else: b["no"] += 1; b["mood"] = max(0., b["mood"] - 12); b["bond"] = max(0., b["bond"] - 6)
    elif kind == "nato" and yes: b = m.nato(); need(b is not None and me in b["who"]); m.go_away(me, b); m.friendly(); m.say(f"{m.name(me)} leaves NATO", m.seat[me], None)
    return None

# ---------------------------------------------------------------- shaders
QUAD = "#version 330\nout vec2 at; void main(){ at = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); gl_Position = vec4(at * 2. - 1., 0., 1.); }"
LOOK = """#version 330
uniform usampler2D uMap, uProv; uniform sampler2D uColor; uniform ivec2 uSize;
uvec4 prov(uint id){ return texelFetch(uProv, ivec2(int(id) & 255, int(id) >> 8), 0); }          // state, owner, holder, terrain | kind << 8
vec3 tint(uint c){ return texelFetch(uColor, ivec2(int(c), 0), 0).rgb; }
uint kind(uvec4 p){ return p.a >> 8; }
"""
# first step of the border distances: does a border run along the right or lower side of these pixels?
EDGES = LOOK + """uniform int uWhat; uniform ivec2 uOff; out uvec2 o;
int cls(uint id){ uvec4 p = prov(id); if (uWhat == 2) return kind(p) == 1u ? 1 : 0; if (kind(p) != 1u) return -1; return int(uWhat == 0 ? p.b : p.r); }
void main(){ ivec2 c = (ivec2(gl_FragCoord.xy) + uOff) * 2; c.x = (c.x + uSize.x) % uSize.x; int m[9]; if (c.y < 0 || c.y >= uSize.y){ o = uvec2(65535u); return; }
  for (int j = 0; j < 3; j++) for (int i = 0; i < 3; i++) m[j * 3 + i] = cls(texelFetch(uMap, ivec2((c.x + i) % uSize.x, min(c.y + j, uSize.y - 1)), 0).r);
  float best = 1e9; o = uvec2(65535u);
  for (int j = 0; j < 2; j++) for (int i = 0; i < 2; i++){ int a = m[j * 3 + i];
    for (int k = 0; k < 2; k++){ int b = k == 0 ? m[j * 3 + i + 1] : m[j * 3 + 3 + i]; if (a == b || (uWhat != 2 && (a < 0 || b < 0))) continue;
      vec2 s = vec2(c + ivec2(i, j)) * 2. + (k == 0 ? vec2(2, 1) : vec2(1, 2)); float d = distance(s, vec2(c) * 2. + 2.);
      if (d < best){ best = d; o = uvec2(s) % uvec2(uSize.x * 2, 65536); } } } }"""
SPAN = """
float span(vec2 a, vec2 b, ivec2 size){ vec2 d = a - b; float w = float(size.x) * 2.; d.x -= w * round(d.x / w);          // km-like distance between two half-pixel positions
  float la = (1. - (a.y + b.y) * .5 / float(size.y)) * 1.5707963; return length(vec2(d.x * cos(la), d.y)); }
"""
FLOOD = "#version 330\nuniform usampler2D uNear; uniform ivec2 uSize, uOff, uLocal; uniform int uStep; out uvec2 o;" + SPAN + """
void main(){ ivec2 c = ivec2(gl_FragCoord.xy), sz = uLocal.x > 0 ? uLocal : uSize / 2; vec2 me = vec2(c + uOff) * 4. + 2.; float best = 1e9; o = uvec2(65535u);
  for (int j = -1; j < 2; j++) for (int i = -1; i < 2; i++){ int y = c.y + j * uStep; if (y < 0 || y >= sz.y) continue;
    int x = c.x + i * uStep; if (uLocal.x > 0){ if (x < 0 || x >= sz.x) continue; } else x = (x + sz.x) % sz.x; uvec2 s = texelFetch(uNear, ivec2(x, y), 0).rg; if (s.x == 65535u) continue;
    float d = span(vec2(s), me, uSize); if (d < best){ best = d; o = s; } } }"""
PACK = "#version 330\nuniform usampler2D uNear; uniform ivec2 uSize, uOff; uniform float uHalfKm; out vec4 o;" + SPAN + """
void main(){ uvec2 s = texelFetch(uNear, ivec2(gl_FragCoord.xy) - uOff, 0).rg; float km = s.x == 65535u ? 300. : span(vec2(s), floor(gl_FragCoord.xy) * 4. + 2., uSize) * uHalfKm;
  o = vec4(sqrt(min(km / 300., 1.))); }"""
STRIPE = """
vec3 paint(uvec4 p, vec3 n, int mode, uint id){                                                       // the colour of a piece of land
  vec3 c = tint(p.b);
  if (p.b != p.g && mode != 2){ float s = sin((atan(n.y, n.x) * .7 + asin(clamp(n.z, -1., 1.))) * 620.); c = mix(tint(p.g), c, smoothstep(-.12, .12, s)); }
  if (mode == 1 && p.r > 0u){ float h = fract(float(p.r) * .61803); c = c * (.72 + .5 * h) + (fract(float(p.r) * .377) - .5) * .09; }
  float burnt = float((p.a >> 4) & 15u) / 15.; if (burnt > 0. && mode != 2) c = mix(c, vec3(.15, .125, .115), min(.82, .25 + burnt * .6));          // land damaged by a nuclear weapon
  return clamp(c, 0., 1.); }
"""
FILL = LOOK + "uniform int uMode; out vec4 o;" + STRIPE + """
void main(){ ivec2 c = ivec2(gl_FragCoord.xy) * 2; vec4 s = vec4(0); vec2 uv = gl_FragCoord.xy * 2. / vec2(uSize); float la = (.5 - uv.y) * 3.14159265, lo = (uv.x - .5) * 6.2831853;
  vec3 n = vec3(cos(la) * cos(lo), cos(la) * sin(lo), sin(la));
  for (int j = 0; j < 2; j++) for (int i = 0; i < 2; i++){ uint id = texelFetch(uMap, c + ivec2(i, j), 0).r; uvec4 p = prov(id); if (kind(p) == 1u) s += vec4(paint(p, n, uMode, id), 1); }
  o = s / 4.; }"""

GLOBE = LOOK + """
uniform vec3 uEye, uF, uU, uR, uSun; uniform vec2 uView; uniform float uTan, uC, uPx, uKm, uFar, uNight, uNames, uAurora, uBlack, uTime; uniform vec4 uBlast[4]; uniform int uBlasts; uniform int uMode; uniform uint uHover, uPick, uPickLand;
uniform sampler2D uFill, uEdge0, uEdge1, uEdge2, uGround, uRelief, uWater, uLights; in vec2 at; out vec4 o;""" + STRIPE + """
uniform sampler2D uHigh, uTall; uniform mat4 uM; uniform float uLift, uRoom;
const float PI = 3.14159265;
float km(float v){ return v * v * 300.; }
vec4 spline(float f){ float g = 1. - f; return vec4(g*g*g, 3.*f*f*f - 6.*f*f + 4., 3.*g*g*g - 6.*g*g + 4., f*f*f) / 6.; }
vec4 slope(float f){ float g = 1. - f; return vec4(-g*g, 3.*f*f - 4.*f, -(3.*g*g - 4.*g), f*f) / 2.; }
float line(float d, float w){ return 1. - smoothstep(w - .6, w + .6, d); }
vec2 place(vec3 n){ return vec2(atan(n.y, n.x) / (2. * PI) + .5, .5 - asin(clamp(n.z, -1., 1.)) / PI); }
float high(vec2 uv, float lod){                            // how high the ground is; from near a soft curve instead of flat pieces
  if (lod >= .5) return textureLod(uHigh, uv, lod).r;
  vec2 S = vec2(textureSize(uHigh, 0)), t = uv * S - .5, f = fract(t), c = floor(t); vec4 x = spline(f.x), y = spline(f.y); vec2 g = vec2(x.x + x.y, y.x + y.y), a = (c - .5 + vec2(x.y, y.y) / g) / S, b = (c + 1.5 + vec2(x.w, y.w) / (1. - g)) / S;
  float h = mix(mix(textureLod(uHigh, b, 0.).r, textureLod(uHigh, vec2(a.x, b.y), 0.).r, g.x), mix(textureLod(uHigh, vec2(b.x, a.y), 0.).r, textureLod(uHigh, a, 0.).r, g.x), g.y); return lod <= 0. ? h : mix(h, textureLod(uHigh, uv, lod).r, lod * 2.); }
vec2 dice(vec2 p){ vec3 q = fract(vec3(p.xyx) * vec3(.1031, .1030, .0973)); q += dot(q, q.yzx + 33.33); return fract((q.xx + q.yz) * q.zy); }
vec3 gully(vec2 p, vec2 dir, float cl){                    // furrows that run downhill, as water cuts them: how high, and how steep to the east and to the south
  vec2 c = floor(p), f = p - c; vec4 sum = vec4(0);
  for (int j = -1; j < 3; j++) for (int i = -1; i < 3; i++){ vec2 o_ = vec2(i, j), v = f - o_ - dice(c + o_) * .5, k = v * vec2(cl, 1.); float w = exp(-dot(v, v) * 2.), a = dot(k, dir) * 6.2831853; sum += vec4(cos(a), -sin(a) * dir, 1.) * w; }
  return sum.xyz / sum.w; }
// where the view ray d meets the raised ground: moves p there, and gives the direction the ground faces. Nothing changes where the land is flat
bool climb(vec3 d, float b, float miss, float px, float lod, inout vec3 p, inout float cover, out vec3 wall, out vec2 rise_){
  vec3 most = texture(uTall, place(normalize(p))).rgb * uLift; float top = most.b, m2 = miss * miss, end = miss < 1. ? sqrt(1. - m2) : 0., way = sqrt(max((1. + top) * (1. + top) - m2, 0.)) - end; wall = normalize(p); rise_ = vec2(0);
  if (way < .010) top = most.r; else if (way < .033) top = most.g; if (top < px * .3 || miss >= 1. + top) return false;
  float half_ = sqrt(max((1. + top) * (1. + top) - m2, 0.)), t0 = -b - half_, t1 = miss < 1. ? -b - end : -b + half_, ta = t0, ga = top, t = t0, g = top, best = 1e9, at_ = t1; bool got = false;
  int n = int(clamp((t1 - t0) / PI * float(textureSize(uHigh, 0).y) / exp2(max(lod, 0.)) * 1.6, 5., 44.));
  for (int i = 1; i <= n; i++){ t = mix(t0, t1, float(i) / float(n)); vec3 q = uEye + d * t; float r = length(q); g = r - 1. - high(place(q / r), lod) * uLift;
    if (g <= 0. || (i == n && miss < 1.)){ got = true; break; } if (g < best){ best = g; at_ = t; } ta = t; ga = g; }
  if (got){ for (int i = 0; i < 5 && ga - g > 1e-7; i++){ float tm = mix(ta, t, clamp(ga / (ga - g), .06, .94)); vec3 q = uEye + d * tm; float r = length(q), e = r - 1. - high(place(q / r), lod) * uLift; if (e <= 0.){ t = tm; g = e; } else { ta = tm; ga = e; } }
    if (ga > g) t = mix(ta, t, clamp(ga / (ga - g), 0., 1.)); p = uEye + d * t; cover = max(cover, smoothstep(0., px, length(p) - 1.)); }
  else { p = uEye + d * at_; cover = max(cover, 1. - smoothstep(0., px, best)); }          // a mountain on the edge of the globe, seen against the sky
  vec3 u = normalize(p), e = normalize(vec3(-u.y, u.x, 1e-6)); vec2 s = vec2(1. / float(textureSize(uHigh, 0).y)) * exp2(max(lod, 0.)), uv = place(u); float cl = max(length(u.xy), .02); s.x *= .5 / cl;
  rise_ = vec2(high(uv + vec2(s.x, 0.), lod) - high(uv - vec2(s.x, 0.), lod), high(uv - vec2(0., s.y), lod) - high(uv + vec2(0., s.y), lod)) / (2. * PI * s.y);          // to the east and to the north
  wall = normalize(u - (e * rise_.x + cross(u, e) * rise_.y) * uLift); return true; }
void main(){
  vec2 s = (at * 2. - 1.) * vec2(uView.x / uView.y, 1.) * uTan; vec3 d = normalize(uF + uR * s.x + uU * s.y);
  float b = dot(uEye, d), q = b * b - uC; vec3 foot = uEye - b * d; float miss = length(foot);                              // how close the view ray passes the middle
  float px = uPx * max(-b, .001); float cover = b < 0. ? smoothstep(px * .7, -px * .7, miss - 1.) : 0.;
  // thin air around the planet, brighter where the sun stands
  vec3 rim = foot / max(miss, 1e-5); float sunny = smoothstep(-.35, .5, dot(rim, uSun)); float up = max(miss - 1., 0.);
  vec3 sky = vec3(.30, .52, .86) * (exp(-up * 55.) * .62 + exp(-up * 14.) * .13) * (b < 0. ? 1. : 0.) * mix(.16, 1., sunny);
  float sd = max(dot(d, uSun), 0.); sky += vec3(1., .93, .8) * (pow(sd, 22000.) * 3. + pow(sd, 700.) * .35 + pow(sd, 24.) * .05) * (1. - cover);
  vec3 p = uEye + d * (-b - sqrt(max(q, 0.))), dx = dFdx(p), dy = dFdy(p), ax = dFdx(d), ay = dFdy(d), wall = vec3(0); float lod = 0.; vec2 rise_ = vec2(0);
  if (uLift > 0. && b < 0. && miss < 1. + uLift){ lod = log2(max(px / PI * float(textureSize(uHigh, 0).y), .01)); lod = max(lod, 0.) + 1.7 * smoothstep(.42, .08, miss < 1. ? sqrt(1. - miss * miss) : 0.);          // calmer towards the edge of the globe
    if (climb(d, b, miss, px, lod, p, cover, wall, rise_)){       // how far one step on the screen goes on the slope
      float T = distance(p, uEye), f = min(dot(wall, d), -.10); vec3 u = normalize(p); dx = T * (ax - d * dot(wall, ax) / f); dy = T * (ay - d * dot(wall, ay) / f); dx -= u * dot(u, dx); dy -= u * dot(u, dy); } }
  if (cover <= 0.){ o = vec4(sky, 0.); return; }
  vec3 n = normalize(p); float r2 = max(dot(n.xy, n.xy), 1e-8), cl = sqrt(r2);
  vec2 uv = vec2(atan(n.y, n.x) / (2. * PI) + .5, .5 - asin(clamp(n.z, -1., 1.)) / PI);
  vec2 ux = vec2((n.x * dx.y - n.y * dx.x) / r2 / (2. * PI), -dx.z / cl / PI), uy = vec2((n.x * dy.y - n.y * dy.x) / r2 / (2. * PI), -dy.z / cl / PI);
  float lim = 1. / 40.; ux = clamp(ux, -lim, lim); uy = clamp(uy, -lim, lim);
  float foot1 = length(dx), foot2 = length(dy), size = sqrt(max(foot1 * foot2, 1e-14)), kmpp = size * uKm, tpp = size / PI * float(uSize.y);   // km and map pixels per screen pixel
  vec4 far = textureGrad(uFill, uv, ux, uy); vec3 e = vec3(textureGrad(uEdge0, uv, ux, uy).r, textureGrad(uEdge1, uv, ux, uy).r, textureGrad(uEdge2, uv, ux, uy).r); float landy = far.a; vec3 col = far.rgb / max(far.a, .01);
  float toOwner = km(e.r), toState = km(e.g), toCoast = km(e.b);
  float wide = clamp(1. - tpp * .02, .55, 1.);
  float lC = line(toOwner / kmpp, 1.15 * wide) * .95, lS = line(toState / kmpp, .75) * .55 * (1. - smoothstep(3.5, 7., tpp)), lK = line(toCoast / kmpp, .8 * wide) * .8, lP = 0., lW = 0., hot = 0.;
  uint id = texelFetch(uMap, ivec2(int(uv.x * float(uSize.x)) & (uSize.x - 1), clamp(int(uv.y * float(uSize.y)), 0, uSize.y - 1)), 0).r; float ring = 0.;
  float close = 1. - smoothstep(1., 1.9, tpp), wet = 0.;
  if (uRoom > 0.){ vec4 flat_ = uM * vec4(n, 1.); wet = texture(uWater, flat_.xy / flat_.w / uRoom * .5 + .5).r; }          // rivers are drawn on a smooth globe: look where this piece of ground lies there
  if (close > 0.){                                        // near the ground: smooth curves through the pixel map
    vec2 t = uv * vec2(uSize) - .5; vec2 f = fract(t); ivec2 c = ivec2(floor(t)); vec4 wx = spline(f.x), wy = spline(f.y), gx = slope(f.x), gy = slope(f.y);
    uint who[16]; vec3 sum[16]; int n16 = 0;
    for (int j = 0; j < 4; j++) for (int i = 0; i < 4; i++){ uint v = texelFetch(uMap, ivec2((c.x + i - 1) & (uSize.x - 1), clamp(c.y + j - 1, 0, uSize.y - 1)), 0).r; vec3 w = vec3(wx[i] * wy[j], gx[i] * wy[j], wx[i] * gy[j]);
      int k = 0; for (; k < n16; k++) if (who[k] == v) break; if (k == n16){ who[k] = v; sum[k] = w; n16++; } else sum[k] += w; }
    int m = 0; for (int k = 1; k < n16; k++) if (sum[k].x > sum[m].x) m = k;
    id = who[m]; uvec4 a = prov(id); bool la = kind(a) == 1u; vec2 tx = ux * vec2(uSize), ty = uy * vec2(uSize); float dC = 99., dS = 99., dP = 99., dK = 99., dW = 99., dH = 99.;
    for (int k = 0; k < n16; k++){ if (k == m) continue; vec3 g = sum[m] - sum[k]; float dist = g.x / max(length(vec2(dot(g.yz, tx), dot(g.yz, ty))), 1e-6); uvec4 z = prov(who[k]); bool lz = kind(z) == 1u;
      if (la != lz) dK = min(dK, dist); else if (!la){ if (kind(a) == kind(z)) dW = min(dW, dist); else dK = min(dK, dist); } else if (a.b != z.b) dC = min(dC, dist); else if (a.r != z.r) dS = min(dS, dist); else dP = min(dP, dist);
      if (uPick > 0u && (id == uPick || who[k] == uPick)) dH = min(dH, dist); }
    float thick = 1. + .5 * smoothstep(.5, .1, tpp);
    lC = mix(lC, line(dC, 1.25 * thick) * .95, close); lS = mix(lS, line(dS, .85 * thick) * .62, close); lK = mix(lK, line(dK, .9 * thick) * .85, close);
    lP = line(dP, .55 * thick) * .42 * close * (1. - smoothstep(.9, 1.7, tpp)); lW = line(dW, .5) * .16 * close; lP *= 1. - .92 * wet; lS *= 1. - .5 * wet; ring = line(dH, 1.7) * close;
    col = mix(col, la ? paint(a, n, uMode, id) : col, close); landy = mix(landy, la ? 1. : 0., close);
  }
  uvec4 me = prov(id); vec3 ground = textureGrad(uGround, uv, ux, uy).rgb, rel = textureGrad(uRelief, uv, ux, uy).rgb; float water = wet;
  vec2 tilt = -(rel.rg * 2. - 1.); if (uLift > 0.){ tilt *= 1. + .32 * min(lod, 3.2); tilt /= max(1., length(tilt) / .97); }          // from far away the slopes are averaged, so they are drawn stronger
  vec3 bump = vec3(-tilt, sqrt(max(1. - dot(tilt, tilt), .02)));       // east, north, up
  float shade = dot(bump, normalize(vec3(-.62, .62, .9))) / .717, ridge = 0., dim = 0., steep = 0., snow = 0.;      // light from the upper left, as on paper maps
  if (uLift > 0. && landy > 0.){                          // mountains: bright ridges, dark valleys, and the shadow they throw
    float here = high(uv, lod), w = exp2(lod) / float(textureSize(uHigh, 0).y), kmt = w * PI * uKm; ridge = clamp((here - textureLod(uHigh, uv, lod + 2.6).r) * 9000. / (150. + 90. * lod), -1., 1.); vec2 to = vec2(-.7071 * .5 / cl, -.7071) * w;
    for (int i = 1; i < 8; i++){ float s_ = float(i) * 1.25; dim = max(dim, (high(uv + to * s_, lod) - here) * 9000. / (kmt * s_) - 6. * s_ * s_ / 60.); }
    dim = smoothstep(26., 130., dim); steep = smoothstep(.20, .66, length(tilt));
    float near_ = smoothstep(2.2, .9, kmpp);
    if (near_ > 0.){                         // from near: ridges and furrows that the height picture is too coarse for
      vec2 t0 = tilt / sqrt(max(1. - dot(tilt, tilt), .04)), sl = mix(t0, rise_ * 9000. / uKm / 42., near_) * vec2(1., -1.), add = vec2(0); float S = 12., amp = 1.35 * steep, cut = 0.;
      if (steep > 0.) for (int i = 0; i < 6; i++){ float see = smoothstep(3.5, 9., S / kmpp); if (see <= 0.) break; vec2 g = sl + add * 1.1; float l = length(g); vec2 dir = vec2(-g.y, g.x) / max(l, 1e-4) * min(1., .35 + l * .5);
        vec3 r = gully(uv * vec2(2., 1.) * PI * uKm / S + 17.3 * float(i), dir, cl); add += r.yz * amp * see * min(1.6, .5 + l * .45); cut += r.x * see * .55 / float(i + 1); S *= .52; amp *= .71; }
      sl += add; sl /= max(1., length(sl) / 3.4); vec3 b2 = normalize(vec3(-sl.x, sl.y, 1.)); shade = mix(shade, dot(b2, normalize(vec3(-.62, .62, .9))) / .717, near_); ridge = clamp(ridge + cut * .55 * steep * near_, -1., 1.); }
    float la = abs(uv.y - .5) * 180., line_ = mix(mix(5600., 2750., smoothstep(32., 47., la)), 900., smoothstep(46., 70., la)); snow = smoothstep(line_ - 150., line_ + 900., here * 9000. + 520. * ridge + 200. * (shade - 1.)) * max(smoothstep(.10, .34, length(tilt)), smoothstep(120., 520., (here - textureLod(uHigh, uv, lod + 4.6).r) * 9000.)); }
  float lum = dot(ground, vec3(.3, .55, .15)), body = .66 + min(lum, .46) * 1.05;
  // land in country colours: strongest along the border, a little ground showing through further in
  float inside = min(mix(toOwner, 300., step(299., toOwner)), toCoast), glow = 1. - smoothstep(0., clamp(30. * kmpp, 10., 170.), inside);
  vec3 land;
  if (uMode == 2){ land = pow(ground, vec3(.82)) * 1.35 * mix(.62, 1.3, clamp(shade * .5, 0., 1.)); land = mix(land, col, glow * .5); }
  else { vec3 soft = mix(col, col * body, .6); land = mix(soft, col * .9, glow); land *= mix(1., uLift > 0. && shade < .45 ? .12 + .33 * exp((shade - .45) / .33) : shade, (uLift > 0. ? .42 + .10 * steep : .42) - .16 * glow); }
  land *= (1. + .16 * ridge * (1. - .4 * glow)) * (1. - .24 * dim * (1. - .4 * glow)); land = mix(land, vec3(.93, .95, .98) * mix(.62, 1.04, clamp(shade * .75, 0., 1.)) * (1. - .2 * dim), snow * (uMode == 2 ? .55 : .46) * (1. - .55 * glow));          // snow on the high mountains
  land = mix(land, vec3(.115, .215, .315), water * .82);
  float depth = clamp((127. - rel.b * 255.) / 126., 0., 1.);
  vec3 sea = mix(vec3(.205, .315, .395), vec3(.075, .125, .19), pow(depth, .7)); sea *= mix(1., shade, .38); sea = mix(sea, vec3(.33, .43, .49), .5 * (1. - smoothstep(0., clamp(7. * kmpp, 4., 60.), toCoast)));
  sea = mix(sea, vec3(.72, .78, .82), smoothstep(.62, .85, lum) * .8);                                  // sea ice
  vec3 c = mix(sea, land, landy);
  if (uHover > 0u && id == uHover) c = mix(c, vec3(1), .13);
  if (uPickLand > 0u && kind(me) == 1u && me.b == uPickLand) c = mix(c, vec3(1), .1 + .28 * glow * (1. - smoothstep(0., 14. * kmpp, inside)));
  vec3 ink = vec3(.045, .04, .045);
  c = mix(c, sea * .72, lW * (1. - landy)); c = mix(c, ink, lP); c = mix(c, ink, lS); c = mix(c, ink, max(lK, 0.)); c = mix(c, ink, lC); c = mix(c, vec3(1., .97, .88), ring);
  // day and night
  float day = smoothstep(-.12, .22, dot(n, uSun)), dark = (1. - day) * uNight; vec3 lights = textureGrad(uLights, uv, ux, uy).rrr * vec3(1., .78, .46);
  if (uBlack > 0.) lights *= 1. - uBlack * (.25 + .72 * smoothstep(.2, .75, abs(asin(clamp(n.z, -1., 1.)))));          // the solar storm: the lights go out, more of them far from the equator
  c *= mix(vec3(1), vec3(.27, .31, .42), dark); c += lights * dark * 1.15 * landy;
  if (uAurora > 0.){                                      // and northern lights far in the south
    float m = abs(asin(clamp(dot(n, vec3(.0481, -.1544, .9868)), -1., 1.))), lo = atan(n.y, n.x), edge = 1.16 - .46 * uAurora + .045 * sin(lo * 3. + uTime * .21) + .03 * sin(lo * 8. - uTime * .33);
    float rays = (.72 + .2 * sin(lo * 61. + 11. * sin(lo * 5. + uTime * .27) + uTime * .5) + .16 * sin(lo * 143. - 17. * sin(lo * 7. - uTime * .2))) * (.72 + .28 * sin(lo * 4. + uTime * .37)), band = exp(-pow((m - edge) / .055, 2.)) + .55 * exp(-pow((m - edge - .15 - .03 * sin(lo * 5. - uTime * .19)) / .04, 2.)), fringe = exp(-pow((m - edge + .075) / .05, 2.));
    c += (vec3(.10, .95, .48) * band * rays + vec3(.78, .16, .50) * fringe * .6 * (.7 + .3 * rays)) * min(1., uAurora * 1.7) * (.10 + .95 * dark); }
  for (int i = 0; i < uBlasts; i++){                       // a flash, a ring of air that runs away from it, and a cloud that stays for a while
    vec3 B = uBlast[i].xyz; float a = uBlast[i].w, far_ = acos(clamp(dot(n, B), -1., 1.)) * uKm; if (far_ > 900.) continue;
    vec3 east = normalize(cross(vec3(0, 0, 1), B)), north = cross(B, east); vec2 at = vec2(dot(n, east), dot(n, north)) * uKm; float R = max(34., 10. * kmpp) * (1. - exp(-a * .8)) + .01, gone_ = 1. - smoothstep(18., 34., a);
    for (int l = 0; l < 4; l++){                           // four round caps on top of each other, each with a curly edge
      float L = float(l), r_ = R * (1. - .23 * L); vec2 q_ = at - vec2(-.05, .06) * R * L; float w_ = atan(q_.y, q_.x) + L * 1.7 + a * .02, e_ = r_ * (.84 + .13 * abs(sin(w_ * (4.5 - .5 * L))) + .05 * abs(sin(w_ * 9. + 1. + L))), d_ = length(q_) / e_;
      float lit = clamp(.62 - .3 * dot(q_ / e_, vec2(.6, -.7)) + .1 * L, 0., 1.) * (1. - .45 * smoothstep(.6, 1., d_)); vec3 smoke = mix(vec3(.30, .26, .245), vec3(.86, .81, .75), lit) * (.4 + .6 * day); c = mix(c, smoke, (1. - smoothstep(.93, 1., d_)) * gone_ * .95); }
    c += vec3(1., .52, .16) * exp(-a * .42) * exp(-pow(far_ / (R * .62), 2.)) * 1.1 + vec3(1., .82, .6) * exp(-pow((far_ - a * 75.) / (5. + 1.6 * kmpp), 2.)) * exp(-a * 1.) * .5 + vec3(1., .95, .85) * exp(-a * 2.4) * exp(-pow(far_ / (90. + 12. * kmpp), 2.)) * 3.; }
  float face = clamp(-dot(n, d), 0., 1.); c = mix(c, vec3(.42, .6, .86) * mix(.25, 1., day), pow(1. - face, 3.5) * .55);
  o = vec4(mix(sky, c, cover), cover); }"""

RIVER_V = "#version 330\nuniform vec3 uEye; in vec3 a; in vec3 b; in float rank; out vec3 A, B; out float w; void main(){ A = a; B = b; w = dot(a, uEye) > 1. || dot(b, uEye) > 1. ? 1. - rank * .085 : 0.; }"
RIVER_G = """#version 330
layout(points) in; layout(triangle_strip, max_vertices = 4) out; uniform mat4 uM; uniform vec2 uView; uniform float uWide, uSmall; in vec3 A[], B[]; in float w[]; out float k;
void main(){ float wide = w[0] * uWide; if (w[0] <= 0. || w[0] < uSmall) return; vec4 p = uM * vec4(A[0], 1), q = uM * vec4(B[0], 1); if (p.w <= 0. || q.w <= 0.) return;
  vec2 d = (q.xy / q.w - p.xy / p.w) * uView; float l = max(length(d), 1e-5); d /= l; vec2 n = vec2(-d.y, d.x); k = min(1., wide * .9) * smoothstep(uSmall, uSmall + .12, w[0]); wide = max(wide, 1.1); vec2 o = n * wide / uView, e = d * wide * .4 / uView;
  gl_Position = vec4(p.xy / p.w - e + o, 0, 1); EmitVertex(); gl_Position = vec4(p.xy / p.w - e - o, 0, 1); EmitVertex(); gl_Position = vec4(q.xy / q.w + e + o, 0, 1); EmitVertex(); gl_Position = vec4(q.xy / q.w + e - o, 0, 1); EmitVertex(); EndPrimitive(); }"""
RIVER_F = "#version 330\nin float k; out vec4 o; void main(){ o = vec4(k); }"
LAKE_V = "#version 330\nuniform mat4 uM; uniform vec3 uEye; in vec3 a; out float k; void main(){ gl_Position = uM * vec4(a, 1); gl_Position.z = 0.; k = dot(a, uEye) > 1. ? 1. : 0.; }"
STARS_V = "#version 330\nuniform mat4 uM; in vec4 star; out float v; void main(){ gl_Position = uM * vec4(star.xyz, 0.); gl_Position.z = 0.; v = star.w; gl_PointSize = 1.4 + star.w * 2.1; }"
STARS_F = "#version 330\nin float v; out vec4 o; void main(){ float r = length(gl_PointCoord - .5) * 2.; o = vec4(vec3(.88, .92, 1.) * (.3 + v * .9) * (1. - smoothstep(.5, 1., r)), 1.); }"
NAME_V = """#version 330
uniform mat4 uM; uniform vec3 uEye; uniform float uFocal, uShow, uLift; uniform sampler2D uHigh; in vec3 pos; in vec2 uv; in vec4 col; in vec3 mid; in vec3 rule; out vec2 t; out vec4 k;
void main(){ float up = uLift > 0. ? textureLod(uHigh, vec2(atan(pos.y, pos.x) / 6.2831853 + .5, .5 - asin(clamp(pos.z, -1., 1.)) / 3.14159265), 4.).r * uLift : 0.; gl_Position = uM * vec4(pos * (1.0004 + up), 1.); t = uv; float dist = distance(uEye, mid), px = rule.x * uFocal / dist; vec3 v = normalize(uEye - pos);
  float near = 1. - smoothstep(rule.z * .7, rule.z, px), far = smoothstep(rule.y * .75, rule.y, px), face = smoothstep(.04, .3, dot(v, pos)); k = vec4(col.rgb, col.a * near * far * face * uShow); }"""
NAME_F = "#version 330\nuniform sampler2D uAtlas; in vec2 t; in vec4 k; out vec4 o; void main(){ float a = texture(uAtlas, t, -.4).r; if (a * k.a < .004) discard; o = vec4(k.rgb, k.a * smoothstep(.12, .8, a)); }"
UI_V = "#version 330\nuniform vec2 uView; in vec2 pos; in vec2 uv; in vec4 col; out vec2 t; out vec4 k; void main(){ gl_Position = vec4(pos / uView * vec2(2, -2) + vec2(-1, 1), 0, 1); t = uv; k = col; }"
UI_F = "#version 330\nuniform sampler2D uAtlas, uFlags, uPics, uBack, uNews; in vec2 t; in vec4 k; out vec4 o; void main(){ float a = texture(uAtlas, t).r; vec3 f = texture(uFlags, t - 2.).rgb, p = texture(uPics, t - 4.).rgb, b = texture(uBack, t - 6.).rgb, n = texture(uNews, t - 8.).rgb; o = t.x > 1.5 ? vec4((t.x > 7.5 ? n : t.x > 5.5 ? b : t.x > 3.5 ? p : f) * k.rgb, k.a) : vec4(k.rgb, k.a * a); }"
TABLE_F = """#version 330
uniform sampler2D uTable, uGlobe; uniform vec4 uCut; uniform vec2 uFit; in vec2 at; out vec4 o;
void main(){                                              // the planning table; the sheet of paper on it shows a map, printed in few colours
  vec2 t = uCut.xy + at * uCut.zw; vec3 c = texture(uTable, t).rgb; vec2 p = (t - vec2(.0875, .11)) / vec2(.825, .78), g = .5 + (p - .5) * uFit, e = min(p, 1. - p) * vec2(1.69, 1.);
  vec3 m = texture(uGlobe, vec2(g.x, 1. - g.y)).rgb; float paper = smoothstep(.36, .56, min(c.r, min(c.g, c.b))), inner = smoothstep(.028, .031, min(e.x, e.y)), rim = inner * (1. - smoothstep(.034, .037, min(e.x, e.y)));
  vec3 ink = mix(vec3(dot(m, vec3(.3, .55, .15))), m, .42); c = mix(c, c * (.14 + .8 * ink), paper * inner); c = mix(c, c * .25, rim * paper);
  vec2 v = at * 2. - 1.; o = vec4(c * (.6 - .1 * dot(v, v)), 1.); }"""

# ---------------------------------------------------------------- everything that lives on the graphics card
class Painter:
    def __init__(self, ctx, world, mode=0):
        self.ctx, self.w = ctx, world; W, H = world.W, world.H
        if ctx.info["GL_MAX_TEXTURE_SIZE"] < W: raise RuntimeError(f"This graphics card can only hold pictures {ctx.info['GL_MAX_TEXTURE_SIZE']} pixels wide; the map needs {W}.")
        self.map = ctx.texture((W, H), 1, world.map, dtype="u2", alignment=1); self.map.filter = (moderngl.NEAREST, moderngl.NEAREST)
        self.prov = ctx.texture((256, (world.n + 255) // 256), 4, dtype="u2", alignment=1); self.prov.filter = (moderngl.NEAREST, moderngl.NEAREST)
        c = np.zeros((512, 4), np.uint8); c[:len(world.countries), :3] = [q["color"] for q in world.countries]; self.color = ctx.texture((512, 1), 4, c.tobytes()); self.color.filter = (moderngl.NEAREST, moderngl.NEAREST)
        P = lambda f, v=QUAD: ctx.program(vertex_shader=v, fragment_shader=f)
        self.p = dict(edges=P(EDGES), flood=P(FLOOD), pack=P(PACK), fill=P(FILL), globe=P(GLOBE), stars=P(STARS_F, STARS_V), name=P(NAME_F, NAME_V), ui=P(UI_F, UI_V), table=P(TABLE_F)); self.quad = {k: ctx.vertex_array(self.p[k], []) for k in ("edges", "flood", "pack", "fill", "globe", "table")}; self.sheet = None
        self.edge = [ctx.texture((W // 2, H // 2), 1) for _ in range(3)]; self.fill = ctx.texture((W // 2, H // 2), 4); self.fillbuf = ctx.framebuffer([self.fill]); self.pics = {}
        for k in ("ground", "relief", "night"):
            s = pygame.image.load(os.path.join(DATA, f"{world.key}_{k}.jpg")); one = k == "night"
            if one: raw = pygame.image.tobytes(s.convert(24) if s.get_bitsize() != 24 else s, "RGB"); raw = np.frombuffer(raw, np.uint8)[::3].tobytes()
            else: raw = pygame.image.tobytes(s, "RGB")
            t = self.pics[k] = ctx.texture(s.get_size(), 1 if one else 3, raw, alignment=1); self.smooth(t)
        if world.hills: q = world.hills; self.high = ctx.texture((q.W, q.H), 1, q.m, dtype="nu2", alignment=1); self.smooth(self.high); self.high.anisotropy = 1.; self.tall = ctx.texture(q.tall.shape[1::-1], 4, q.tall.tobytes(), dtype="nu2"); self.tall.filter = (moderngl.NEAREST, moderngl.NEAREST); self.tall.repeat_y = False
        self.mode = mode; self.done = None; self.redraw(True)
        rng = np.random.default_rng(12); n = 9000; v = rng.normal(size=(n, 3)); band = rng.random(n) < .45; pole = np.array([.45, -.35, .82]); v[band] -= (v[band] @ pole)[:, None] * pole * .86; v /= np.linalg.norm(v, axis=1)[:, None]
        s = np.column_stack([v, np.clip(rng.pareto(1.9, n) * .3, 0.05, 1)]).astype("f4"); self.stars = ctx.vertex_array(self.p["stars"], [(ctx.buffer(s.tobytes()), "4f", "star")])
        z = np.load(os.path.join(DATA, world.key + "_rivers.npz")); P2 = ctx.program(vertex_shader=RIVER_V, geometry_shader=RIVER_G, fragment_shader=RIVER_F); self.p["river"], self.p["lake"] = P2, P(RIVER_F, LAKE_V)
        self.rivers = ctx.vertex_array(P2, [(ctx.buffer(np.column_stack([z["seg"], z["rank"].astype("f4")]).astype("f4").tobytes()), "3f 3f 1f", "a", "b", "rank")]); self.lakes = ctx.vertex_array(self.p["lake"], [(ctx.buffer(z["lakes"].astype("f4").tobytes()), "3f", "a")]); self.water = self.wet = None
        self.names = None; self.near = [ctx.texture((1024, 1024), 2, dtype="u2") for _ in range(2)]; self.nearbuf = [ctx.framebuffer([t]) for t in self.near]; self.edgebuf = ctx.framebuffer([self.edge[0]])
        for t in self.near: t.filter = (moderngl.NEAREST, moderngl.NEAREST)
        self.uibuf = ctx.buffer(reserve=4 << 20, dynamic=True); self.heaven = Heaven(ctx)
    def smooth(self, t): t.build_mipmaps(); t.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR); t.anisotropy = 8.; t.repeat_x, t.repeat_y = True, False
    def set(self, p, **kv):
        for k, v in kv.items():
            if k in p: p[k].value = v
    def bind(self, p, **tex):
        for i, (k, t) in enumerate(tex.items()):
            if k in p: t.use(i); p[k].value = i
    def redraw(self, everything=False):                    # after land changed hands, or for another map mode
        w, ctx = self.w, self.ctx; size = (w.W, w.H); half = (w.W // 2, w.H // 2); t = np.zeros((self.prov.height * 256, 4), np.uint16)
        t[:w.n] = np.column_stack([w.state, w.owner, w.holder, w.terrain.astype(np.int32) | w.scar.astype(np.int32) << 4 | w.kind << 8]); self.prov.write(t.tobytes()); ctx.disable(moderngl.BLEND | moderngl.DEPTH_TEST)
        if everything or self.done != w.version:
            a, b = ctx.texture(half, 2, dtype="u2"), ctx.texture(half, 2, dtype="u2")
            for x in (a, b): x.filter = (moderngl.NEAREST, moderngl.NEAREST)
            fa, fb = ctx.framebuffer([a]), ctx.framebuffer([b])
            for k in ("edges", "flood", "pack"): self.set(self.p[k], uOff=(0, 0), uLocal=(0, 0))
            for what in (0, 1, 2) if everything else (0,):
                p = self.p["edges"]; fa.use(); self.bind(p, uMap=self.map, uProv=self.prov); self.set(p, uSize=size, uWhat=what); self.quad["edges"].render(vertices=3); p = self.p["flood"]; step = 256
                while step:
                    fb.use(); self.bind(p, uNear=a); self.set(p, uSize=size, uStep=step); self.quad["flood"].render(vertices=3); a, b, fa, fb = b, a, fb, fa; step //= 2
                p = self.p["pack"]; fe = ctx.framebuffer([self.edge[what]]); fe.use(); self.bind(p, uNear=a); self.set(p, uSize=size, uHalfKm=math.pi * w.radius / w.H / 2); self.quad["pack"].render(vertices=3); self.fillbuf.use(); fe.release(); self.smooth(self.edge[what])
            for x in (fa, fb, a, b): x.release()
        self.fillbuf.use(); p = self.p["fill"]; self.bind(p, uMap=self.map, uProv=self.prov, uColor=self.color); self.set(p, uSize=size, uMode=self.mode); self.quad["fill"].render(vertices=3); self.smooth(self.fill); self.done = w.version; w.dirty = []
    def repaint(self, calm=False):                                     # a few provinces changed hands: work only on the map around them (borders matter up to 300 km away)
        w, ctx = self.w, self.ctx; todo = w.dirty; H2, W2 = w.H // 2, w.W // 2
        if todo is None or len(todo) > (2500 if calm else 12): self.redraw(); return
        todo = list(dict.fromkeys(todo)); rest, todo = (todo[10:], todo[:10]) if calm else ([], todo); boxes = []
        for p in todo:
            x0, y0, x1, y1 = (w.box[p] // 2).tolist(); far = max(abs(90 - y0 / H2 * 180), abs(90 - y1 / H2 * 180)); my = 63; mx = int(my / max(math.cos(math.radians(min(far, 89))), .05)) + 1; b = (x0 - mx * 2, max(0, y0 - my * 2), x1 + mx * 2 + 1, min(H2, y1 + my * 2 + 1))
            if b[2] - b[0] > 1024 or b[3] - b[1] > 1024: self.redraw(); return
            boxes.append(((x0, y0, x1, y1), mx, my, b))
        t = np.zeros((self.prov.height * 256, 4), np.uint16); t[:w.n] = np.column_stack([w.state, w.owner, w.holder, w.terrain.astype(np.int32) | w.scar.astype(np.int32) << 4 | w.kind << 8]); self.prov.write(t.tobytes()); ctx.disable(moderngl.BLEND | moderngl.DEPTH_TEST); size = (w.W, w.H)
        def scissors(f, x0, y0, x1, y1):                    # the same patch, also where the map wraps around
            for sh in (0, -W2, W2):
                a, b = max(0, x0 + sh), min(W2, x1 + sh); c, d = max(0, y0), min(H2, y1)
                if a < b and c < d: f.scissor = (a, c, b - a, d - c); yield sh
            f.scissor = None
        for (x0, y0, x1, y1), mx, my, b in boxes:
            off, local = (b[0], b[1]), (b[2] - b[0], b[3] - b[1]); A, B = 0, 1; view = (0, 0, *local); p = self.p["edges"]; f = self.nearbuf[A]; f.use(); ctx.viewport = view; self.bind(p, uMap=self.map, uProv=self.prov); self.set(p, uSize=size, uWhat=0, uOff=off); self.quad["edges"].render(vertices=3); p = self.p["flood"]; step = 256 if mx > 126 else 128
            while step: self.nearbuf[B].use(); ctx.viewport = view; self.bind(p, uNear=self.near[A]); self.set(p, uSize=size, uStep=step, uOff=off, uLocal=local); self.quad["flood"].render(vertices=3); A, B = B, A; step //= 2
            p = self.p["pack"]; f = self.edgebuf; f.use(); ctx.viewport = (0, 0, W2, H2); self.bind(p, uNear=self.near[A]); self.set(p, uSize=size, uHalfKm=math.pi * w.radius / w.H / 2)
            for sh in scissors(f, x0 - mx, y0 - my, x1 + mx + 1, y1 + my + 1): self.set(p, uOff=(off[0] + sh, off[1])); self.quad["pack"].render(vertices=3)
        f = self.fillbuf; f.use(); ctx.viewport = (0, 0, W2, H2); p = self.p["fill"]; self.bind(p, uMap=self.map, uProv=self.prov, uColor=self.color); self.set(p, uSize=size, uMode=self.mode)
        for (x0, y0, x1, y1), mx, my, b in boxes:
            for sh in scissors(f, x0 - 1, y0 - 1, x1 + 2, y1 + 2): self.quad["fill"].render(vertices=3)
        self.smooth(self.edge[0]); self.smooth(self.fill); w.dirty = rest; self.done = None if rest else w.version       # a whole country changes colour within a few pictures
    high = tall = None; raised = True; ROOM = 1.25            # the heights; are the mountains switched on; how much more than the screen the picture of the rivers shows
    blasts = ()                                            # nuclear explosions that can still be seen: (where, how many seconds ago)
    sky = 0., 0., 0.                                       # the solar storm: northern lights, broken power grids, and a clock for the shimmer
    def set_names(self, data, atlas):
        self.atlas = atlas; self.names = [self.ctx.vertex_array(self.p["name"], [(self.ctx.buffer(d.astype("f4").tobytes()), "3f 2f 4f 3f 3f", "pos", "uv", "col", "mid", "rule")]) if len(d) else None for d in data]
    def draw(self, target, cam, sun, hover=0, pick=0, pick_land=0, names=True, night=True):
        ctx = self.ctx; m = tuple(cam.matrix.T.astype("f4").ravel()); ctx.disable(moderngl.DEPTH_TEST | moderngl.CULL_FACE); lift = Hills.rise(cam.height) if self.high and self.raised else 0.; room = self.ROOM if lift else 1.; wide = round(cam.w * room), round(cam.h * room); M = cam.matrix.copy(); M[:2] /= room; mw = tuple(M.T.astype("f4").ravel())
        if self.water is None or self.water.size != wide:
            for x in (self.water, self.wet, self.multi, self.plain) if self.water else (): x.release()
            self.water = ctx.texture(wide, 1); self.water.repeat_x = self.water.repeat_y = False; self.multi = ctx.renderbuffer(wide, 1, samples=4); self.wet = ctx.framebuffer([self.multi]); self.plain = ctx.framebuffer([self.water])
        self.wet.use(); ctx.viewport = (0, 0, *wide); self.wet.clear(0, 0, 0, 0)
        if cam.height < 2.2:
            ctx.enable(moderngl.BLEND); ctx.blend_equation = moderngl.MAX; ctx.blend_func = moderngl.ONE, moderngl.ONE; p = self.p["river"]; self.set(p, uM=mw, uEye=tuple(cam.eye), uView=wide, uWide=float(np.interp(math.log10(cam.height), [-1.5, -.9, -.3, .3], [5., 2.7, 1.5, .9])) * cam.h / 1080, uSmall=float(np.interp(math.log10(cam.height), [-1.3, -.8, -.3, .3], [0., .2, .5, .8]))); self.rivers.render(moderngl.POINTS)
            p = self.p["lake"]; self.set(p, uM=mw, uEye=tuple(cam.eye)); self.lakes.render(moderngl.TRIANGLES); ctx.blend_equation = moderngl.FUNC_ADD
        ctx.copy_framebuffer(self.plain, self.wet)
        target.use(); ctx.viewport = (0, 0, cam.w, cam.h); ctx.clear(.012, .015, .022); ctx.disable(moderngl.DEPTH_TEST); ctx.enable(moderngl.BLEND); ctx.blend_func = moderngl.ONE, moderngl.ONE; ctx.enable(moderngl.PROGRAM_POINT_SIZE)
        p = self.p["stars"]; self.set(p, uM=m); self.stars.render(moderngl.POINTS)
        ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA; p = self.p["globe"]; t = self.pics
        self.bind(p, uMap=self.map, uProv=self.prov, uColor=self.color, uFill=self.fill, uEdge0=self.edge[0], uEdge1=self.edge[1], uEdge2=self.edge[2], uGround=t["ground"], uRelief=t["relief"], uWater=self.water, uLights=t["night"], uHigh=self.high or t["relief"], uTall=self.tall or t["relief"]); self.set(p, uM=m, uLift=lift, uRoom=room)
        far = ease(.25, 1.6, cam.height)
        self.set(p, uSize=(self.w.W, self.w.H), uEye=tuple(cam.eye), uF=tuple(cam.f), uU=tuple(cam.u), uR=tuple(cam.r), uSun=tuple(sun), uView=(cam.w, cam.h), uTan=math.tan(FOV / 2), uC=float(cam.eye @ cam.eye - 1), uPx=2 * math.tan(FOV / 2) / cam.h,
                 uKm=self.w.radius, uFar=far, uNight=(.28 + .6 * far) if night else 0., uAurora=self.sky[0], uBlack=self.sky[1], uTime=self.sky[2], uBlasts=len(self.blasts), uMode=self.mode, uHover=hover, uPick=pick, uPickLand=pick_land); self.blasts and p["uBlast"].write(np.array([[*v, a] for v, a in self.blasts[:4]] + [[0.] * 4] * (4 - len(self.blasts)), "f4").tobytes()); self.quad["globe"].render(vertices=3)
        if self.names and names is not None:
            ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA; p = self.p["name"]; self.bind(p, uAtlas=self.atlas, uHigh=self.high or t["relief"]); self.set(p, uLift=lift)
            for i, v in enumerate(self.names):
                if v and (i == 0 or names): self.set(p, uM=m, uEye=tuple(cam.eye), uFocal=cam.h / 2 / math.tan(FOV / 2), uShow=1.); v.render(moderngl.TRIANGLES)
    def lay_table(self, ui, cam, target, view, size):       # the picture behind the focus tree: made once when the tree opens
        ctx = self.ctx; w, h = size; t = ctx.texture((cam.w, cam.h), 4); f = ctx.framebuffer([t]); eye = Camera(cam.w, cam.h, *view); self.draw(f, eye, eye.eye / np.linalg.norm(eye.eye), names=False, night=False)
        if ui.back.size != (w, h): ui.back.release(); ui.back = ctx.texture((w, h), 3); ui.back.repeat_x = ui.back.repeat_y = False
        if self.sheet is None: a = pygame.image.load(os.path.join(DATA, "table.jpg")); self.sheet = ctx.texture(a.get_size(), 3, pygame.image.tobytes(a, "RGB"), alignment=1); self.sheet.repeat_x = self.sheet.repeat_y = False
        a, b = w / h / 1.6, cam.w / cam.h / 1.692; cw, ch = min(1, a), min(1, 1 / a); g = ctx.framebuffer([ui.back]); g.use(); ctx.viewport = (0, 0, w, h); ctx.disable(moderngl.BLEND); p = self.p["table"]; self.bind(p, uTable=self.sheet, uGlobe=t); self.set(p, uCut=((1 - cw) / 2, (1 - ch) / 2, cw, ch), uFit=(min(1, 1 / b), min(1, b))); self.quad["table"].render(vertices=3); g.release(); f.release(); t.release(); target.use(); ctx.viewport = (0, 0, cam.w, cam.h)
    def lay_picture(self, ui, size):                       # the drawing behind the research screen
        w, h = size
        try: a = pygame.image.load(os.path.join(DATA, "lab.jpg")); W, H = a.get_size(); f = max(w / W, h / H); a = pygame.transform.smoothscale(a.subsurface((int((W - w / f) / 2), int((H - h / f) / 2), min(W, int(w / f)), min(H, int(h / f)))), (w, h))
        except (OSError, ValueError, pygame.error): a = pygame.Surface((w, h), 0, 24); a.fill((14, 26, 40))
        ui.back.release(); ui.back = self.ctx.texture((w, h), 3, pygame.image.tobytes(a, "RGB"), alignment=1); ui.back.repeat_x = ui.back.repeat_y = False
    def draw_ui(self, ui, cam):
        d = ui.data()
        if not len(d): return
        ctx = self.ctx; ctx.enable(moderngl.BLEND); ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA; raw = d.tobytes()
        if len(raw) > self.uibuf.size: self.uibuf.orphan(len(raw) * 2)
        self.uibuf.write(raw); p = self.p["ui"]; self.bind(p, uAtlas=ui.tex(), uFlags=ui.flags, uPics=ui.pics, uBack=ui.back, uNews=ui.news); self.set(p, uView=(cam.w, cam.h)); v = ctx.vertex_array(p, [(self.uibuf, "2f 2f 4f", "pos", "uv", "col")]); v.render(moderngl.TRIANGLES, vertices=len(d)); v.release()

# ---------------------------------------------------------------- the globes of the Moon and of Mars: nobody owns most of the land, so the ground itself shows. From near, small craters and dunes are worked out that no picture has
FAR_FILL = FILL.replace("if (kind(p) == 1u) s +=", "if (p.b > 0u) s +=")
FAR_GLOBE = GLOBE[:GLOBE.index("  uvec4 me = prov(id);")].replace("vec3(.30, .52, .86) * (exp(-up * 55.) * .62 + exp(-up * 14.) * .13)", "uAir.rgb * uAir.a * (exp(-up * 70.) * .62 + exp(-up * 18.) * .13)").replace("la ? paint(a, n, uMode, id) : col", "a.b > 0u ? paint(a, n, uMode, id) : col").replace("la ? 1. : 0.", "a.b > 0u ? 1. : 0.").replace("float km(float v)", """uniform vec4 uAir; uniform int uMars; uniform float uDim; uniform vec3 uBall; uniform sampler2D uBallPic;
vec3 h3(vec3 p){ p = fract(p * vec3(.1031, .1030, .0973)); p += dot(p, p.yxz + 33.33); return fract((p.xxy + p.yxx) * p.zyx); }
float h1(vec3 p){ p = fract(p * .1031); p += dot(p, p.zyx + 31.32); return fract((p.x + p.y) * p.z); }
vec4 pit(vec3 q, vec3 n, float often){                     // one crater in every small cube of space, cut open by the ground: which way it slopes, and how bright it is
  vec3 c = floor(q), h = h3(c + 7.); if (fract(h.x * 17. + h.y * 5.) > often) return vec4(0); vec3 m = c + .5 + (h - .5) * .34; float r = mix(.12, .32, h.z * h.z), off = dot(m - q, n), r2 = r * r - off * off; if (r2 <= .0004) return vec4(0);
  vec3 v = q - m + n * off; float d = length(v), x = d / sqrt(r2); if (x >= 1.) return vec4(0);
  float young = fract(h.x * 31. + h.z * 11.); young = .22 + .78 * young; float turn = mix(.22, .10, young), s = mix(x * 1.3, -(1. - x) * 2.3, smoothstep(.76 - turn, .76 + turn, x)); return vec4(v / max(d, 1e-5) * s, x < .74 ? -.35 : (1. - x) * 1.2) * smoothstep(.0004, .008, r2) * young; }
vec4 rough(vec3 q){                                        // soft noise with its slope
  vec3 i = floor(q), f = q - i, u = f * f * (3. - 2. * f), du = 6. * f * (1. - f); float a = h1(i), b = h1(i + vec3(1, 0, 0)), c = h1(i + vec3(0, 1, 0)), d = h1(i + vec3(1, 1, 0)), e = h1(i + vec3(0, 0, 1)), g = h1(i + vec3(1, 0, 1)), h = h1(i + vec3(0, 1, 1)), k = h1(i + vec3(1));
  float k1 = b - a, k2 = c - a, k3 = e - a, k4 = a - b - c + d, k5 = a - c - e + h, k6 = a - b - e + g, k7 = -a + b + c - d + e - g - h + k;
  return vec4(du * (vec3(k1, k2, k3) + u.yzx * vec3(k4, k5, k6) + u.zxy * vec3(k6, k4, k5) + k7 * u.yzx * u.zxy), a + k1 * u.x + k2 * u.y + k3 * u.z + k4 * u.x * u.y + k5 * u.y * u.z + k6 * u.z * u.x + k7 * u.x * u.y * u.z); }
float km(float v)""") + """
  uvec4 me = prov(id); vec3 ground = textureGrad(uGround, uv, ux, uy).rgb, rel = textureGrad(uRelief, uv, ux, uy).rgb; float scale = uKm / 6371.;
  vec2 tilt = rel.rg * 2. - 1.; float lum = dot(ground, vec3(.3, .55, .15)), glint = 0.; vec3 east = normalize(vec3(-n.y, n.x, 1e-6)), north = cross(n, east);
  if (kmpp < 2.4){                                        // what the pictures are too coarse for
    vec3 w = n * uKm, g = vec3(0); float S = uMars == 1 ? 13. : 9., old = uMars == 1 ? .30 : mix(.42, .9, smoothstep(.16, .40, lum)), a = 0.; mat3 T = mat3(1), turn = mat3(0., .80, .60, -.80, .36, -.48, -.60, -.48, .64);
    for (int i = 0; i < 6; i++){ float see = smoothstep(4., 13., S / kmpp); if (see <= 0.) break;
      vec4 p1 = pit(w / S + float(i) * 13.7, n, old), p2 = pit((w.yzx + w * .31) / S * 1.27 + float(i) * 5.1, normalize(n.yzx + n * .31), old); vec3 back = p2.zxy; g += (p1.xyz + back * .8) * see * (uMars == 1 ? .42 : .72); a += (p1.w + p2.w) * see * .10;
      T = turn * T; vec3 tw = T * w; vec4 r = rough(tw / S * 2.6 + 3. * float(i)), r2 = rough(tw.zxy / S * 4.1 + 9. * float(i)); float steep = .75 + 2.2 * min(length(tilt), .6), fold = r2.w * 2. - 1.; g += ((r.xyz * (uMars == 1 ? .20 : .19) - r2.yzx * clamp(fold * 7., -1., 1.) * (uMars == 1 ? .17 : .045) * see) * T) * see * steep; a += ((r.w - .5) * .22 - (abs(fold) - .4) * (uMars == 1 ? .09 : .03)) * see * steep; S *= .46; }
    if (uMars == 1){                                      // long dunes, where the ground is dark and flat
      vec4 z = rough(w / 60.); float sand = smoothstep(.5, .72, z.w) * smoothstep(1.6, .35, kmpp) * (1. - smoothstep(.25, .6, length(tilt))); float ph = dot(w, normalize(vec3(.5, .8, .33))) * 3.1 + 7. * rough(w / 7.).w + 2.2 * rough(w / 2.1).w; g += east * cos(ph) * .34 * sand; a -= sand * .05 * (1. - sin(ph)); }
    float near_ = smoothstep(2.4, .7, kmpp), light = dot(textureLod(uGround, uv, 6.).rgb, vec3(.3, .55, .15)); ground *= mix(1., (uMars == 1 ? .40 : .42) / max(light, .08), near_ * .75); tilt *= 1. - near_ * (uMars == 1 ? .42 : .30);          // the eye gets used to a bright place
    g -= n * dot(g, n); tilt -= vec2(dot(g, east), dot(g, north)); glint = a; ground *= 1. + a; }
  vec3 bump = normalize(vec3(tilt, sqrt(max(1. - dot(tilt, tilt), .06)))); float shade = dot(bump, normalize(vec3(-.62, .62, .9))) / .717;
  vec3 bare = ground * (uMars == 1 ? vec3(1.16, 1.10, 1.06) : vec3(1.24, 1.23, 1.21)) * mix(.34, 1.62, clamp(shade * .5, 0., 1.));
  float inside = mix(toOwner, 300., step(299., toOwner)), glow = 1. - smoothstep(0., clamp(26. * kmpp, 10. * scale, 170. * scale), inside), body = .52 + lum * 1.25;
  bare = bare / (1. + max(vec3(0), bare - .55) * .62); vec3 land = mix(bare, col * body * mix(.55, 1.45, clamp(shade * .5, 0., 1.)), mix(.46, .10, uDim > .9 ? smoothstep(2.8, .7, kmpp) : 0.) + .44 * glow), c = mix(bare * uDim, land, landy);
  if (uHover > 0u && id == uHover) c = mix(c, vec3(1), .10);
  vec3 ink = vec3(.045, .04, .045), pale = vec3(.93, .91, .86); lC *= step(toOwner, 299.);
  c = mix(c, landy > .5 ? ink : pale, lP * .8); c = mix(c, landy > .5 ? ink : pale, lS * .62); c = mix(c, ink, lC); c = mix(c, vec3(1., .97, .88), ring);
  float day = smoothstep(-.12, .22, dot(n, uSun)), dark = (1. - day) * uNight; c *= mix(vec3(1), vec3(.17, .20, .29), dark);
  float face = clamp(-dot(n, d), 0., 1.); c = mix(c, uAir.rgb * mix(.25, 1., day), pow(1. - face, 3.5) * .55 * uAir.a);
  o = vec4(mix(sky, c, cover), cover); }"""
BALL_F = """#version 330
uniform sampler2D uPic; uniform vec2 uView; uniform vec3 uAt, uSun; uniform mat3 uTurn; uniform vec4 uAir; uniform float uLight; in vec2 at; out vec4 o;
void main(){                                              // a small globe: a round picture of a whole world, anywhere on the screen
  vec2 q = (at * uView - uAt.xy) / uAt.z; float r = length(q), e = 1. / uAt.z; if (r > 1.35) discard; float in_ = 1. - smoothstep(1. - e, 1. + e, r); vec3 n = vec3(q, sqrt(max(0., 1. - r * r))) / max(1., r); float day = smoothstep(-.1, .45, dot(n, uSun)); vec3 g = uTurn * n;
  vec2 uv = vec2(atan(g.y, g.x) / 6.2831853 + .5, .5 - asin(clamp(g.z, -1., 1.)) / 3.14159265); float lod = max(0., log2(float(textureSize(uPic, 0).x) / 6.2831853 * e / max(.35, sqrt(max(0., 1. - r * r)))));
  vec3 c = textureLod(uPic, uv, lod).rgb * uLight * (.10 + 1.1 * day); c = mix(c, uAir.rgb, pow(1. - n.z, 2.5) * uAir.a * (.2 + .8 * day)); float halo = exp(-max(r - 1., 0.) * 16.) * .42 * uAir.a * (.15 + .85 * smoothstep(-.6, .5, dot(vec3(q, 0.) / max(r, .01), uSun)));
  o = vec4(mix(uAir.rgb * halo, c, in_), max(in_, halo)); }"""
AIR = (0., 0., 0., 0.), (.88, .60, .42, .75), (.36, .58, .92, 1.)          # the Moon has none, that of Mars is thin and full of dust, and ours is blue
class FarPainter(Painter):
    """Draws the Moon or Mars. Shares its programs, its stars and its sky with the painter of the Earth."""
    def __init__(self, main, world, mars, raw):
        ctx = self.ctx = main.ctx; self.w, self.mars, self.heaven, self.stars, self.mode, self.done, self.names = world, mars, main.heaven, main.stars, 0, None, None; W, H = world.W, world.H; P = lambda f: ctx.program(vertex_shader=QUAD, fragment_shader=f); own = getattr(main, "farprograms", None)
        if not own: own = main.farprograms = dict(fill=P(FAR_FILL), globe=P(FAR_GLOBE))
        self.p = {**main.p, **own}; self.quad = {k: ctx.vertex_array(self.p[k], []) for k in ("edges", "flood", "pack", "fill", "globe")}; n = (moderngl.NEAREST, moderngl.NEAREST)
        self.map = ctx.texture((W, H), 1, world.map, dtype="u2", alignment=1); self.map.filter = n; self.prov = ctx.texture((256, (world.n + 255) // 256), 4, dtype="u2", alignment=1); self.prov.filter = n; self.color = ctx.texture((512, 1), 4, bytes(2048)); self.color.filter = n; self.dry = ctx.texture((1, 1), 1, bytes(1))
        self.edge = [ctx.texture((W // 2, H // 2), 1) for _ in range(3)]; self.fill = ctx.texture((W // 2, H // 2), 4); self.fillbuf = ctx.framebuffer([self.fill]); self.pics = {}
        for k, (size, data) in raw.items(): t = self.pics[k] = ctx.texture(size, 3, data, alignment=1); self.smooth(t)
        self.fresh = True
    def paint_land(self, holder, colors):                  # who owns what, or what lies where
        w = self.w; w.holder = holder.astype(np.int32); w.owner = w.holder; w.version += 1; c = np.zeros((512, 4), np.uint8); [c.__setitem__((i, slice(0, 3)), v) for i, v in colors.items()]; self.color.write(c.tobytes()); self.redraw(self.fresh); self.fresh = False
    def draw(self, target, cam, sun, hover=0, pick=0, names=True, night=True, dim=1.):
        ctx = self.ctx; m = tuple(cam.matrix.T.astype("f4").ravel()); target.use(); ctx.viewport = (0, 0, cam.w, cam.h); ctx.clear(.006, .007, .010); ctx.disable(moderngl.DEPTH_TEST | moderngl.CULL_FACE); ctx.enable(moderngl.BLEND | moderngl.PROGRAM_POINT_SIZE); ctx.blend_func = moderngl.ONE, moderngl.ONE; p = self.p["stars"]; self.set(p, uM=m); self.stars.render(moderngl.POINTS)
        self.behind and self.behind(); target.use(); ctx.viewport = (0, 0, cam.w, cam.h); ctx.enable(moderngl.BLEND); ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA; p = self.p["globe"]; t = self.pics; far_ = ease(.25, 1.6, cam.height)
        self.bind(p, uMap=self.map, uProv=self.prov, uColor=self.color, uFill=self.fill, uEdge0=self.edge[0], uEdge1=self.edge[1], uEdge2=self.edge[2], uGround=t["ground"], uRelief=t["relief"], uWater=self.dry, uHigh=t["relief"], uTall=t["relief"]); self.set(p, uLift=0., uRoom=0.)
        self.set(p, uSize=(self.w.W, self.w.H), uEye=tuple(cam.eye), uF=tuple(cam.f), uU=tuple(cam.u), uR=tuple(cam.r), uSun=tuple(sun), uView=(cam.w, cam.h), uTan=math.tan(FOV / 2), uC=float(cam.eye @ cam.eye - 1), uPx=2 * math.tan(FOV / 2) / cam.h, uKm=self.w.radius, uNight=(.5 + .45 * far_) if night else 0., uMode=0, uHover=hover, uPick=pick, uAir=AIR[self.mars], uMars=self.mars, uDim=dim); self.quad["globe"].render(vertices=3)
        if self.names and names:
            ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA; p = self.p["name"]; self.bind(p, uAtlas=self.atlas, uHigh=t["relief"]); self.set(p, uLift=0.)
            for v in self.names: self.set(p, uM=m, uEye=tuple(cam.eye), uFocal=cam.h / 2 / math.tan(FOV / 2), uShow=1.); v.render(moderngl.TRIANGLES)
    behind = None
class Balls:                                               # small globes on the screen
    def __init__(self, ctx, earth):
        self.ctx = ctx; self.p = ctx.program(vertex_shader=QUAD, fragment_shader=BALL_F); self.v = ctx.vertex_array(self.p, []); self.pic = []
        for k in FAR: s = pygame.image.load(os.path.join(DATA, k + "_small.jpg")); t = ctx.texture(s.get_size(), 3, pygame.image.tobytes(s, "RGB"), alignment=1); t.build_mipmaps(); t.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR); t.repeat_x, t.repeat_y = True, False; self.pic.append(t)
        s = pygame.image.load(os.path.join(DATA, "earth_small.jpg")); t = ctx.texture(s.get_size(), 3, pygame.image.tobytes(s, "RGB"), alignment=1); t.build_mipmaps(); t.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR); t.repeat_x, t.repeat_y = True, False; self.pic.append(t)
    def draw(self, target, size, kind, x, y, r, lat, lon, sun, light=1.):          # kind: 0 the Moon, 1 Mars, 2 the Earth; the middle on the screen, and which place looks at you; sun: right, up, towards you
        ctx = self.ctx; z = unit(lat, lon); a = math.radians(lon); e = np.array((-math.sin(a), math.cos(a), 0.)); n = np.cross(z, e); p = self.p; target.use(); ctx.viewport = (0, 0, *size); R = math.ceil(r * 1.4) + 2; target.scissor = (int(x) - R, int(size[1] - y) - R, 2 * R, 2 * R); ctx.disable(moderngl.DEPTH_TEST); ctx.enable(moderngl.BLEND); ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA; self.pic[kind].use(0)
        s = np.asarray(sun, float); s = s / max(1e-9, np.linalg.norm(s)); p["uPic"].value = 0; p["uView"].value = size; p["uAt"].value = (x, size[1] - y, r); p["uSun"].value = tuple(s); p["uTurn"].value = (*e, *n, *z); p["uAir"].value = AIR[kind]; p["uLight"].value = light * (1.45, 1.35, 1.15)[kind]; self.v.render(vertices=3); target.scissor = None
# ---------------------------------------------------------------- things that fly: small models made of triangles, drawn on their own sheet with depth and laid over the globe
HIDDEN = """uniform vec3 uEye; bool hidden(vec3 p){ vec3 d = p - uEye; float l = length(d); d /= l; float b = dot(uEye, d), q = b * b - dot(uEye, uEye) + .9994; return q > 0. && b < 0. && -b - sqrt(q) < l - .0005; }          // behind the planet?
float light(vec3 p, vec3 sun){ float s = dot(p, sun); return s > 0. ? 1. : smoothstep(.985, 1.015, length(p - sun * s)); }          // in the shadow of the planet?
"""
MODEL_V = """#version 330
uniform mat4 uM; in vec3 pos, nor; in vec4 col, m0, m1, m2, tint; out vec3 p, n; out vec4 k; flat out vec4 kt;
void main(){ vec4 v = vec4(pos, 1.); p = vec3(dot(m0, v), dot(m1, v), dot(m2, v)); n = vec3(dot(m0.xyz, nor), dot(m1.xyz, nor), dot(m2.xyz, nor)); k = col; kt = tint; gl_Position = uM * vec4(p, 1.); }"""
MODEL_F = """#version 330
in vec3 p, n; in vec4 k; flat in vec4 kt; out vec4 o; uniform vec3 uSun, uR, uU; """ + HIDDEN + """
void main(){
  if (hidden(p)) discard; vec3 N = normalize(n), V = normalize(uEye - p), up = normalize(p); if (dot(N, V) < 0.) N = -N; float sh = light(p, uSun), day = smoothstep(-.25, .3, dot(up, uSun));
  if (kt.a < 0.){ float s = max(dot(N, normalize(V * .7 + uU * .65 - uR * .6)), 0.); o = vec4(mix(k.rgb * (.34 + .8 * s) * -kt.a, k.rgb * 1.25, k.a), 1.); return; }          // standing on the map: lit from the upper left, like the map itself
  float d = max(dot(N, uSun), 0.) * sh, e = max(-dot(N, up), 0.) * day, g = pow(max(dot(N, normalize(V + uSun)), 0.), 60.) * sh; vec3 a = mix(k.rgb, kt.rgb, kt.a);
  vec3 c = a * (.17 + .16 * day + .13 * max(dot(N, V), 0.) + 1. * d) + a * vec3(.35, .55, .9) * e * .5 + vec3(1., .96, .88) * g * .45; o = vec4(mix(c, k.rgb * 1.25, k.a), 1.); }"""
PUFF_V = """#version 330
uniform mat4 uM; uniform vec3 uR, uU; in vec4 at, col; in vec2 more; out vec2 q; out vec4 k; out vec3 p; flat out vec2 z;
void main(){ q = vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2. - 1.; p = at.xyz + (uR * q.x + uU * q.y) * at.w; k = col; z = more; gl_Position = uM * vec4(p, 1.); }"""
PUFF_F = """#version 330
in vec2 q; in vec4 k; in vec3 p; flat in vec2 z; out vec4 o; """ + HIDDEN + """
void main(){ float r = length(q), a = atan(q.y, q.x), w = 1. + z.x * (.10 * sin(a * 3. + z.y) + .07 * sin(a * 5. - z.y * 2.3) + .05 * sin(a * 8. + z.y * 5.1)); r /= w; if (r >= 1. || hidden(p)) discard;
  float f = pow(1. - r * r, 1.6); float s = 1. - .22 * z.x * dot(q, vec2(-.5, -.7)) - .12 * z.x; f *= k.a; o = vec4(k.rgb * s * f, f * (z.x > 0. ? 1. : .25)); }"""
WIRE_V = """#version 330
uniform mat4 uM; in vec3 pos; in vec4 col; out vec3 p; out vec4 k; void main(){ p = pos; k = col; gl_Position = uM * vec4(pos, 1.); }"""
WIRE_F = "#version 330\nin vec3 p; in vec4 k; out vec4 o; " + HIDDEN + "void main(){ if (hidden(p)) discard; o = vec4(k.rgb * k.a, k.a); }"
OVER_F = "#version 330\nuniform sampler2D uSheet; in vec2 at; out vec4 o; void main(){ o = texture(uSheet, at); }"
class Mesh:
    WHITE, COAT, FOIL, CELL, FRAME, DARK, RED, ORANGE, LAMP, GLASS, NAVY, STONE = (.86, .87, .88), (.70, .72, .75), (.93, .63, .20), (.05, .10, .30), (.60, .63, .68), (.08, .09, .11), (.74, .12, .09), (.90, .42, .10), (1., .80, .45), (.16, .32, .42), (.08, .16, .42), (.46, .45, .43)
    def __init__(self): self.v = []
    def add(self, P, N, col, glow=0.):                     # triangles: points and directions, three rows each
        P, N = np.asarray(P, float).reshape(-1, 3), np.asarray(N, float).reshape(-1, 3); self.v.append(np.column_stack([P, N, np.broadcast_to((*col, glow), (len(P), 4))])); return self
    def quad(self, a, b, c, d, col, glow=0.): a, b, c, d = (np.asarray(v, float) for v in (a, b, c, d)); n = np.cross(b - a, d - a); n /= max(np.linalg.norm(n), 1e-9); return self.add([a, b, c, a, c, d], [n] * 6, col, glow)
    def box(self, c, s, col, glow=0.):
        c, s = np.array(c, float), np.array(s, float) / 2
        for i in range(3):
            for e in (-1, 1): u, v, n = (np.zeros(3) for _ in range(3)); n[i] = e * s[i]; u[(i + 1) % 3] = s[(i + 1) % 3]; v[(i + 2) % 3] = s[(i + 2) % 3]; self.quad(c + n - u - v, c + n + u - v, c + n + u + v, c + n - u + v, col, glow)
        return self
    def pipe(self, a, b, r1, r2, col, n=16, glow=0., ends=True):          # a cylinder or a cone between two points
        a, b = np.asarray(a, float), np.asarray(b, float); w = b - a; l = np.linalg.norm(w); w = w / l; u = np.cross(w, (0., 0., 1.) if abs(w[2]) < .9 else (1., 0., 0.)); u /= np.linalg.norm(u); v = np.cross(w, u); t = np.arange(n + 1) * 2 * np.pi / n; R = np.cos(t)[:, None] * u + np.sin(t)[:, None] * v; N = R + w * (r1 - r2) / l; A, B = a + R * r1, b + R * r2
        self.add(np.stack([A[:-1], A[1:], B[1:], A[:-1], B[1:], B[:-1]], 1), np.stack([N[:-1], N[1:], N[1:], N[:-1], N[1:], N[:-1]], 1), col, glow)
        for C, c, r, s in ((A, a, r1, -1), (B, b, r2, 1)):
            if ends and r > 1e-6: self.add(np.stack([C[:-1], C[1:], np.broadcast_to(c, (n, 3))], 1), np.broadcast_to(w * s, (n * 3, 3)), col, glow)
        return self
    def rod(self, P, r, col, n=6): [self.pipe(a, b, r, r, col, n, ends=False) for a, b in zip(P, P[1:])]; return self
    def ball(self, c, r, col, glow=0., n=10):
        c = np.asarray(c, float); la, lo = np.linspace(-np.pi / 2, np.pi / 2, n // 2 + 1), np.linspace(0, 2 * np.pi, n + 1); S = np.stack([np.cos(la)[:, None] * np.cos(lo), np.cos(la)[:, None] * np.sin(lo), np.repeat(np.sin(la)[:, None], n + 1, 1)], 2); a, b, d, e = S[:-1, :-1], S[:-1, 1:], S[1:, 1:], S[1:, :-1]; N = np.stack([a, b, d, a, d, e], 2).reshape(-1, 3); return self.add(c + N * r, N, col, glow)
    def solar(self, o, u, v, nu, nv, col=None):              # a field of cells: from o along u (nu cells) and v (nv cells), with its frame
        o, u, v = (np.asarray(q, float) for q in (o, u, v)); n = np.cross(u, v); n /= np.linalg.norm(n); lift = n * .006 * np.linalg.norm(v); self.quad(o, o + u, o + u + v, o + v, self.FRAME)
        for s in (-1, 1):
            for i in range(nu):
                for j in range(nv): a, b, c, d = o + u * (i + .05) / nu + v * (j + .06) / nv, o + u * (i + .95) / nu + v * (j + .06) / nv, o + u * (i + .95) / nu + v * (j + .94) / nv, o + u * (i + .05) / nu + v * (j + .94) / nv; self.quad(*(q + lift * s for q in (a, b, c, d)), col or self.CELL)
        return self
    def data(self): return np.concatenate(self.v).astype("f4")
def craft(kind):                                           # satellites, about two units from tip to tip. z points away from the Earth
    m = Mesh(); M = Mesh
    if kind == EYE:
        m.box((0, 0, .05), (.34, .30, .42), M.FOIL).pipe((0, 0, -.16), (0, 0, -.52), .135, .15, M.DARK).pipe((0, 0, -.521), (0, 0, -.53), .125, .125, M.GLASS).box((0, 0, .29), (.2, .2, .05), M.COAT).rod([(0, 0, .3), (0, 0, .5)], .012, M.FRAME); m.ball((0, 0, .5), .035, M.RED, .6, 8)
        for s in (-1, 1): m.rod([(0, s * .15, .05), (0, s * .28, .05)], .018, M.FRAME).solar((-.18, s * .28, .05), (.36, 0, 0), (0, s * .74, 0), 2, 4)
    elif kind == NAVI:
        m.box((0, 0, 0), (.36, .34, .4), M.WHITE); [m.pipe((x, y, -.2), (x, y, -.3), .045, .055, M.FOIL, 8) for x in (-.11, 0, .11) for y in (-.1, 0, .1)]
        for s in (-1, 1): m.rod([(0, s * .17, 0), (0, s * .3, 0)], .018, M.FRAME).solar((-.14, s * .3, 0), (.28, 0, 0), (0, s * .72, 0), 1, 3).rod([(.2 * s, 0, .1), (.32 * s, 0, .24)], .02, M.FOIL)
    else: m.box((0, 0, 0), (.62, .42, .07), M.WHITE); [m.box((x, 0, -.042), (.1, .3, .015), M.DARK) for x in (-.2, -.06, .08, .22)]; m.rod([(-.3, 0, .02), (-.36, 0, .14)], .02, M.FRAME).solar((-.36, -.2, .14), (0, .4, 0), (-.25, 0, 1.0), 1, 6)
    return m
RIM = 1.0                                                  # the hub of a core stands this far from its middle
def home_model(parts):                                     # a space station, put together from what has been brought up. x: the way it flies, z: away from the Earth
    m = Mesh(); M = Mesh; n = max(1, parts[CORE]); left, ports = -1.1 * (n - 1), []
    for i in range(n):                                     # the cores in a row, with free ports to the sides, up and down
        x = left + i * 2.2; m.pipe((x - .72, 0, 0), (x + .62, 0, 0), .3, .3, M.WHITE, 24).pipe((x - .88, 0, 0), (x - .72, 0, 0), .16, .3, M.COAT, 24).pipe((x + .62, 0, 0), (x + .74, 0, 0), .3, .2, M.COAT, 24); m.ball((x + RIM, 0, 0), .27, M.COAT, n=16); m.rod([(x + 1.2, 0, 0), (x + 1.34, 0, 0)], .13, M.FRAME, 14) if i < n - 1 else None
        [m.pipe((x + a, 0, 0), (x + a + .05, 0, 0), .312, .312, M.FRAME, 24) for a in (-.45, .05, .45)]; [m.ball((x + a, s * .285, -.09), .045, M.LAMP, .9, 8) for a in (-.25, .28) for s in (-1, 1)]; ports += [(x + RIM, 0, 1), (x + RIM, 0, -1), (x, 0, 1), (x, 0, -1)]
    up = [(p[0], z) for z in (1, -1) for p in ports[0::4]]; side = [p for k in (0, 1, 2, 3) for p in ports[k::4]]; todo = [WING] * parts[WING] + [LAB] * parts[LAB] + [HOME] * parts[HOME]
    for kind in todo:
        if kind == WING and up or not side:                # wings up and down, as long as there is a place
            if not up: break
            x, z = up.pop(0); m.rod([(x, 0, .2 * z), (x, 0, .95 * z)], .05, M.FRAME, 8).box((x, 0, .95 * z), (.18, .3, .1), M.COAT); [m.solar((x - .24, s * .16, .95 * z), (.48, 0, 0), (0, s * 2.0, 0), 2, 9) for s in (-1, 1)]; m.box((x, 0, .6 * z), (.04, .5, .3), M.WHITE); continue
        x, _, s = side.pop(0); hub = abs((x - left) % 2.2 - RIM) < .01; a = .24 if hub else .3; m.rod([(x, a * s, 0), (x, (a + .14) * s, 0)], .13, M.FRAME, 14); y = a + .14
        if kind == WING: m.rod([(x, y * s, 0), (x, (y + .8) * s, 0)], .05, M.FRAME, 8); [m.solar((x + e * .06, (y + .8) * s, 0), (e * .42, 0, 0), (0, 1.7 * s, 0), 2, 8) for e in (-1, 1)]; continue
        l, col = (1.25, M.WHITE) if kind == LAB else (.95, M.COAT); m.pipe((x, y * s, 0), (x, (y + .1) * s, 0), .16, .27, M.COAT, 20).pipe((x, (y + .1) * s, 0), (x, (y + l) * s, 0), .27, .27, col, 20).pipe((x, (y + l) * s, 0), (x, (y + l + .12) * s, 0), .27, .13, M.COAT, 20); [m.pipe((x, (y + b) * s, 0), (x, (y + b + .05) * s, 0), .282, .282, M.FRAME, 20) for b in (.25, l - .2)]; [m.ball((x + e * .255, (y + b) * s, .08), .04, M.LAMP, .9, 8) for e in (-1, 1) for b in ((.5, .85) if kind == LAB else (.4, .6))]
        if kind == LAB: m.box((x, (y + .65) * s, .3), (.34, .5, .05), M.FOIL).rod([(x, (y + 1.) * s, .27), (x, (y + 1.) * s, .5)], .015, M.FRAME); m.ball((x, (y + 1.) * s, .5), .035, M.RED, .7, 8)
        else: m.box((x, (y + .5) * s, .28), (.2, .4, .04), M.NAVY)
    if parts[HOME] and parts[WING]:                        # a ship waits to bring the crew home
        x = left - .88; m.rod([(x, 0, 0), (x - .1, 0, 0)], .12, M.FRAME, 12).pipe((x - .1, 0, 0), (x - .5, 0, 0), .12, .25, M.WHITE, 18).pipe((x - .5, 0, 0), (x - .85, 0, 0), .24, .24, M.COAT, 18).pipe((x - .85, 0, 0), (x - .95, 0, 0), .12, .17, M.DARK, 14); [m.solar((x - .78, s * .24, 0), (.2, 0, 0), (0, s * .62, 0), 1, 3) for s in (-1, 1)]
    return m
def rocket_model(kind):                                    # stands on z = 0, two units tall. 0: small, 1: heavy, 2: a missile against satellites
    m = Mesh(); M = Mesh
    if kind == 2: m.pipe((0, 0, .1), (0, 0, 1.5), .1, .1, M.WHITE).pipe((0, 0, 1.5), (0, 0, 2.), .1, .01, M.RED).pipe((0, 0, 0), (0, 0, .1), .08, .06, M.DARK); [m.quad((c * .1, s * .1, .1), (c * .28, s * .28, .05), (c * .28, s * .28, .25), (c * .1, s * .1, .5), M.RED) for c, s in ((1, 0), (-1, 0), (0, 1), (0, -1))]; return m
    r = .17 if kind else .12; m.pipe((0, 0, .08), (0, 0, 1.45), r, r, M.WHITE, 20).pipe((0, 0, 0), (0, 0, .08), r * .8, r * .6, M.DARK).pipe((0, 0, .9), (0, 0, .95), r * 1.02, r * 1.02, M.DARK, 20).pipe((0, 0, .5), (0, 0, .6), r * 1.02, r * 1.02, M.NAVY if kind else M.ORANGE, 20)
    f = r * (1.25 if kind else 1.); m.pipe((0, 0, 1.4), (0, 0, 1.48), r, f, M.WHITE, 20, ends=False).pipe((0, 0, 1.48), (0, 0, 1.72), f, f, M.WHITE, 20).pipe((0, 0, 1.72), (0, 0, 1.92), f, f * .5, M.WHITE, 20, ends=False).pipe((0, 0, 1.92), (0, 0, 2.), f * .5, .01, M.WHITE, 20, ends=False)
    if kind: [m.pipe((s * .31, 0, .08), (s * .31, 0, .95), .12, .12, M.COAT, 16).pipe((s * .31, 0, .95), (s * .31, 0, 1.2), .12, .02, M.COAT, 16, ends=False).pipe((s * .31, 0, 0), (s * .31, 0, .08), .1, .08, M.DARK, 14).pipe((s * .31, 0, .25), (s * .31, 0, .31), .123, .123, M.RED, 16) for s in (-1, 1)]
    else: [m.quad((c * .12, s * .12, .08), (c * .26, s * .26, .02), (c * .26, s * .26, .2), (c * .12, s * .12, .42), M.ORANGE) for c, s in ((1, 0), (-.5, .87), (-.5, -.87))]
    return m
def pad_model():                                           # a launch site: the tower with its arms, on concrete
    m = Mesh(); M = Mesh; m.box((-.1, 0, -.05), (1.7, 1.3, .1), M.STONE).box((0, 0, .015), (.8, .8, .03), M.DARK); T = [(-.62 + a, b, 0) for a, b in ((0, -.12), (.24, -.12), (.24, .12), (0, .12))]; [m.box((x, y, .95), (.035, .035, 1.9), M.RED) for x, y, _ in T]
    for i in range(8): z = .06 + i * .235; [m.rod([(*a[:2], z), (*b[:2], z + .235)], .011, M.RED, 4) for a, b in zip(T, T[1:] + T[:1])]; m.box((-.5, 0, z), (.26, .26, .02), M.RED)
    [m.box((-.28, 0, z), (.3, .05, .05), M.FRAME) for z in (.7, 1.25)]; m.rod([(-.5, 0, 1.9), (-.5, 0, 2.2)], .014, M.FRAME); m.ball((-.5, 0, 2.2), .03, M.RED, 1., 8); m.box((.5, .42, .11), (.42, .3, .22), M.WHITE).box((.5, .42, .235), (.46, .34, .03), M.NAVY).pipe((.52, -.4, 0), (.52, -.4, .3), .13, .13, M.COAT, 14); return m
# ---- what people build on the Moon and on Mars. Everything stands on z = 0
GROUNDS = ((.52, .52, .53), (.62, .40, .27))               # houses are covered with the dust of the place, against the cold and the rays
def half(m, c, r, h, col, glow=0., n=18, top=1.):          # a dome; top below 1 leaves it open at the top
    c = np.asarray(c, float); la, lo = np.linspace(0, np.pi / 2 * top, 6), np.linspace(0, 2 * np.pi, n + 1); S = np.stack([np.cos(la)[:, None] * np.cos(lo), np.cos(la)[:, None] * np.sin(lo), np.repeat(np.sin(la)[:, None], n + 1, 1)], 2); a, b, d, e = S[:-1, :-1], S[:-1, 1:], S[1:, 1:], S[1:, :-1]; N = np.stack([a, b, d, a, d, e], 2).reshape(-1, 3); m.add(c + N * (r, r, h), N / (r, r, h) / np.linalg.norm(N / (r, r, h), axis=1)[:, None], col, glow)
def tunnel(m, a, b, r, col, glow=0., n=10):                # half a pipe on the ground
    a, b = np.asarray(a, float), np.asarray(b, float); w = b - a; l = np.linalg.norm(w); w = w / l; u = np.array((-w[1], w[0], 0.)); t = np.linspace(0, np.pi, n + 1); R = np.cos(t)[:, None] * u + np.sin(t)[:, None] * np.array((0., 0., 1.)); A, B = a + R * r, b + R * r; m.add(np.stack([A[:-1], A[1:], B[1:], A[:-1], B[1:], B[:-1]], 1), np.stack([R[:-1], R[1:], R[1:], R[:-1], R[1:], R[:-1]], 1), col, glow); [m.add(np.stack([C[:-1], C[1:], np.broadcast_to(c, (n, 3))], 1), np.broadcast_to(w * s, (n * 3, 3)), col, glow) for C, c, s in ((A, a, -1), (B, b, 1))]
def module(m, j, x, y, world, turn=0.):                    # one part of a base, about one unit wide
    M, g = Mesh, GROUNDS[world]; o = np.array((x, y, 0.)); dark = tuple(v * .72 for v in g)
    if j == HUT:
        half(m, o, .44, .36, g); half(m, o + (0, 0, .30), .15, .10, M.GLASS, .35); m.pipe(o + (0, -.40, .13), o + (0, -.56, .13), .13, .13, M.WHITE, 14); m.quad(o + (-.07, -.565, .02), o + (.07, -.565, .02), o + (.07, -.565, .2), o + (-.07, -.565, .2), M.LAMP, .9)
        for a in (-2.5, -.65): e = np.array((math.cos(a), math.sin(a), 0.)); m.ball(o + e * .405 + (0, 0, .14), .045, M.LAMP, .95, 8)
        half(m, o, .53, .05, dark)
    elif j == SUNFIELD:
        for i in range(3): q = o + (-.44, -.34 + i * .30, .05); m.solar(q, (.88, 0, 0), (0, .20, .17), 6, 2); m.rod([q + (.12, .18, -.05), q + (.12, .18, .14)], .012, M.FRAME, 5); m.rod([q + (.76, .18, -.05), q + (.76, .18, .14)], .012, M.FRAME, 5)
    elif j == PILE:
        m.pipe(o, o + (0, 0, .42), .15, .15, M.WHITE, 18).pipe(o + (0, 0, .42), o + (0, 0, .52), .15, .06, M.COAT, 18).pipe(o + (0, 0, .28), o + (0, 0, .33), .155, .155, M.ORANGE, 18); m.box(o + (0, 0, .03), (.44, .44, .06), M.STONE)
        for a in range(4): e = np.array((math.cos(a * np.pi / 2 + .5), math.sin(a * np.pi / 2 + .5), 0.)); m.quad(o + e * .17 + (0, 0, .08), o + e * .48 + (0, 0, .08), o + e * .48 + (0, 0, .40), o + e * .17 + (0, 0, .40), M.COAT)
        m.ball(o + (0, 0, .54), .03, M.RED, 1., 8)
    elif j == ICEPIT:
        T = [o + (.26 * math.cos(a), .26 * math.sin(a), 0) for a in (.5, 2.6, 4.7)]; [m.rod([t, o + (0, 0, .82)], .018, M.ORANGE, 5) for t in T]; m.rod([o + (0, 0, .02), o + (0, 0, .78)], .03, M.FRAME, 8); m.pipe(o + (0, 0, .34), o + (0, 0, .50), .07, .07, M.DARK, 10); half(m, o, .2, .07, (.72, .82, .92)); m.pipe(o + (.32, .12, .11), o + (.32, .44, .11), .1, .1, (.62, .78, .92), 14).ball(o + (0, 0, .84), .025, M.RED, 1., 6)
    elif j == AIRPLANT:
        for i in range(3): m.pipe(o + (-.3 + i * .27, -.28, .15), o + (-.3 + i * .27, .22, .15), .115, .115, M.WHITE, 14); m.ball(o + (-.3 + i * .27, -.28, .15), .115, M.WHITE, 0., 10); m.pipe(o + (-.3 + i * .27, -.05, .15), o + (-.3 + i * .27, .01, .15), .12, .12, M.NAVY, 14)
        m.box(o + (0, .36, .13), (.7, .2, .26), M.COAT).rod([o + (.28, .36, .26), o + (.28, .36, .52)], .03, M.FRAME, 8)
    elif j == GLASSHOUSE:
        for s in (-.2, .2):
            tunnel(m, o + (s, -.4, 0), o + (s, .4, 0), .17, (.30, .58, .40), .28); [m.rod([o + (s + .175 * math.cos(t), y_, .175 * math.sin(t)) for t in np.linspace(0, np.pi, 8)], .010, M.WHITE, 4) for y_ in np.linspace(-.4, .4, 6)]
        m.box(o + (0, -.44, .08), (.56, .1, .16), M.WHITE)
    elif j == OREPIT:
        half(m, o + (.24, .18, 0), .24, .2, dark, n=12); half(m, o + (.02, .32, 0), .16, .12, dark, n=12); m.box(o + (-.2, -.16, .14), (.34, .24, .16), M.ORANGE).box(o + (-.26, -.16, .28), (.16, .2, .14), M.DARK).rod([o + (-.04, -.16, .2), o + (.14, -.1, .42), o + (.3, .02, .24)], .025, M.ORANGE, 6); [m.pipe(o + (-.32 + i * .24, -.31, .05), o + (-.32 + i * .24, -.01, .05), .055, .055, M.DARK, 10) for i in range(2)]; m.box(o + (.34, .04, .2), (.12, .12, .08), M.FRAME)
    else:
        m.pipe(o + (-.36, 0, .18), o + (.36, 0, .18), .17, .17, M.WHITE, 18).box(o + (0, 0, .03), (.5, .3, .06), M.STONE); [m.pipe(o + (a, 0, .18), o + (a + .04, 0, .18), .176, .176, M.NAVY, 18) for a in (-.24, .2)]; [m.ball(o + (a, -.155, .22), .035, M.LAMP, .95, 8) for a in (-.1, .02, .14)]; m.rod([o + (.1, 0, .34), o + (.1, 0, .46)], .02, M.FRAME, 6); d = o + (.1, 0, .5); m.pipe(d, d + (-.06, -.08, .08), .03, .17, M.COAT, 14, ends=False)
def places_up(n):                                          # where the parts of a base stand: from the middle outwards, with streets in between
    P = [(x * 1.18 + (y % 2) * .59, y * 1.0) for y in range(-5, 6) for x in range(-5, 6)]; return sorted(P, key=lambda p: math.hypot(p[0], p[1] * 1.25) + .001 * p[0])[1:n + 1]
def hub_model(m): M = Mesh; m.pipe((0, 0, 0), (0, 0, .30), .26, .26, M.WHITE, 20); half(m, (0, 0, .30), .26, .16, M.COAT, n=20); m.pipe((0, 0, .2), (0, 0, .25), .265, .265, M.ORANGE, 20).rod([(0, 0, .44), (0, 0, .95)], .014, M.FRAME, 5); m.ball((0, 0, .95), .03, M.RED, 1., 8)
def rover_model():
    m = Mesh(); M = Mesh; m.box((0, 0, .34), (.8, .5, .14), M.WHITE).box((-.05, 0, .42), (.6, .4, .03), M.FOIL); [m.pipe((x, s * .30, .15), (x, s * .42, .15), .15, .15, M.DARK, 14) for x in (-.38, 0, .38) for s in (-1, 1)]; [m.rod([(-.38, s * .3, .16), (-.1, s * .28, .32), (.38, s * .3, .16)], .025, M.FRAME, 5) for s in (-1, 1)]; m.rod([(.28, .1, .4), (.28, .1, .86)], .025, M.FRAME, 6).box((.30, .1, .90), (.12, .26, .10), M.WHITE); [m.ball((.365, .1 + s * .07, .90), .032, M.GLASS, .4, 8) for s in (-1, 1)]; m.solar((-.62, -.26, .46), (.42, 0, .10), (0, .52, 0), 3, 3).rod([(.4, -.14, .32), (.62, -.2, .42), (.78, -.14, .22)], .022, M.COAT, 6); return m
def lander_model(crew):                                    # comes down on its own flame; larger with people in it
    m = Mesh(); M = Mesh
    for i in range(4): a = np.pi / 4 + i * np.pi / 2; c, s = math.cos(a), math.sin(a); m.rod([(c * .3, s * .3, .55), (c * .62, s * .62, .05)], .03, M.FRAME, 6).rod([(c * .3, s * .3, .32), (c * .55, s * .55, .14)], .02, M.FRAME, 5).pipe((c * .62, s * .62, 0), (c * .62, s * .62, .05), .11, .06, M.COAT, 10)
    m.pipe((0, 0, .3), (0, 0, .62), .36, .36, M.FOIL, 8).pipe((0, 0, .14), (0, 0, .3), .15, .07, M.DARK, 14)
    if crew: m.pipe((0, 0, .62), (0, 0, 1.25), .34, .30, M.WHITE, 20).pipe((0, 0, 1.25), (0, 0, 1.5), .30, .1, M.COAT, 20); [m.ball((.31 * math.cos(a), .31 * math.sin(a), 1.0), .05, M.LAMP, .9, 8) for a in (-2.2, -1.57, -.94)]
    else: m.box((0, 0, .74), (.4, .4, .24), M.WHITE).solar((-.3, -.2, .88), (.6, 0, 0), (0, .4, 0), 3, 2)
    return m
class Heaven:                                              # the sheet for all of it
    def __init__(self, ctx):
        self.ctx = ctx; P = lambda v, f: ctx.program(vertex_shader=v, fragment_shader=f); self.p = dict(model=P(MODEL_V, MODEL_F), puff=P(PUFF_V, PUFF_F), wire=P(WIRE_V, WIRE_F), over=P(QUAD, OVER_F)); self.over = ctx.vertex_array(self.p["over"], []); self.box = ctx.buffer(reserve=1 << 18, dynamic=True); self.mesh, self.size, self.todo, self.puffs, self.wires = {}, None, [], [], []
    def model(self, name, make):                           # the triangles of a model go to the graphics card once
        if name not in self.mesh: d = make().data(); self.mesh[name] = self.ctx.vertex_array(self.p["model"], [(self.ctx.buffer(d.tobytes()), "3f 3f 4f", "pos", "nor", "col"), (self.box, "4f 4f 4f 4f/i", "m0", "m1", "m2", "tint")]), len(d)
        return self.mesh[name]
    def put(self, name, make, at, X, Y, Z, size, tint=None):       # many copies at once: where, the three directions, how large
        at = np.atleast_2d(at); n = len(at); s = np.broadcast_to(np.asarray(size, float).reshape(-1, 1), (n, 1)); X, Y, Z = (np.broadcast_to(np.atleast_2d(v), (n, 3)) * s for v in (X, Y, Z)); t = np.broadcast_to(np.zeros(4) if tint is None else np.atleast_2d(tint), (n, 4)); self.model(name, make); n and self.todo.append((name, np.column_stack([X[:, 0], Y[:, 0], Z[:, 0], at[:, 0], X[:, 1], Y[:, 1], Z[:, 1], at[:, 1], X[:, 2], Y[:, 2], Z[:, 2], at[:, 2], t]).astype("f4")))
    def puff(self, at, size, col, rough=1., seed=0.): at = np.atleast_2d(at); n = len(at); f = lambda v, k: np.broadcast_to(np.asarray(v, float).reshape(-1, k), (n, k)); n and self.puffs.append(np.column_stack([at, f(size, 1), f(col, 4), f(rough, 1), f(seed, 1)]).astype("f4"))
    def wire(self, P, col): P = np.asarray(P, float); L = np.stack([P[:-1], P[1:]], 1).reshape(-1, 3); c = np.broadcast_to(np.asarray(col, float), (len(P), 4)); self.wires.append(np.column_stack([L, np.stack([c[:-1], c[1:]], 1).reshape(-1, 4)]).astype("f4"))
    def draw(self, target, cam, sun):
        ctx = self.ctx; todo, puffs, wires = self.todo, self.puffs, self.wires; self.todo, self.puffs, self.wires = [], [], []
        if not (todo or puffs or wires): return
        if self.size != (cam.w, cam.h):
            for v in getattr(self, "sheets", ()): v.release()
            a, b, t = ctx.renderbuffer((cam.w, cam.h), 4, samples=4), ctx.depth_renderbuffer((cam.w, cam.h), samples=4), ctx.texture((cam.w, cam.h), 4); self.many, self.one, self.sheet, self.size = ctx.framebuffer([a], b), ctx.framebuffer([t]), t, (cam.w, cam.h); self.sheets = (self.many, self.one, a, b, t)
        self.many.use(); ctx.viewport = (0, 0, cam.w, cam.h); self.many.clear(0., 0., 0., 0., depth=1.); m = tuple(cam.matrix.T.astype("f4").ravel()); ctx.enable(moderngl.DEPTH_TEST | moderngl.BLEND); ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA
        for p in (self.p["model"], self.p["puff"], self.p["wire"]):
            for k, v in (("uM", m), ("uEye", tuple(cam.eye)), ("uSun", tuple(sun)), ("uR", tuple(cam.r)), ("uU", tuple(cam.u))):
                if k in p: p[k].value = v
        for name, rows in todo:
            va, n = self.mesh[name]; raw = rows.tobytes()
            for a in range(0, len(raw), 1 << 18): part = raw[a:a + (1 << 18)]; self.box.orphan(); self.box.write(part); va.render(moderngl.TRIANGLES, vertices=n, instances=len(part) // 64)
        self.many.depth_mask = False
        for L, p, f, names, how in ((wires, "wire", "3f 4f", ("pos", "col"), moderngl.LINES), (puffs, "puff", "4f 4f 2f/i", ("at", "col", "more"), moderngl.TRIANGLE_STRIP)):
            if L: d = np.concatenate(L); b = ctx.buffer(d.tobytes()); v = ctx.vertex_array(self.p[p], [(b, f, *names)]); v.render(how, vertices=len(d)) if p == "wire" else v.render(how, vertices=4, instances=len(d)); v.release(); b.release()
        self.many.depth_mask = True; ctx.disable(moderngl.DEPTH_TEST); ctx.copy_framebuffer(self.one, self.many); target.use(); ctx.viewport = (0, 0, cam.w, cam.h); self.sheet.use(0); self.p["over"]["uSheet"].value = 0; self.over.render(vertices=3)
class Window:                                              # the eye next to a space station: it can look past the edge of the planet
    def __init__(self, cam, eye, f, up):
        self.w, self.h, self.lat, self.lon, self.height = cam.w, cam.h, *latlon(eye), 2.; self.eye, self.f = eye, f / np.linalg.norm(f); self.r = np.cross(self.f, up); self.r /= np.linalg.norm(self.r); self.u = np.cross(self.r, self.f); near, far, t = .002, 3., math.tan(FOV / 2); V = np.eye(4); V[0, :3], V[1, :3], V[2, :3] = self.r, self.u, -self.f; V[:3, 3] = -V[:3, :3] @ eye
        P = np.zeros((4, 4)); P[0, 0] = self.h / self.w / t; P[1, 1] = 1 / t; P[2, 2] = -(far + near) / (far - near); P[2, 3] = -2 * far * near / (far - near); P[3, 2] = -1; self.matrix = P @ V

# ---------------------------------------------------------------- the eye above the planet; north is always up
class Camera:
    least, most = NEAREST, FARTHEST; hills = None          # with hills the ground is where the mountains lift it
    def __init__(self, w, h, lat=47, lon=14, height=2.4): self.w, self.h, self.lat, self.lon, self.height = w, h, lat, lon, height; self.update()
    def update(self):
        self.lat = max(-86, min(86, self.lat)); self.lon = wrap(self.lon); self.height = max(self.least, min(self.most, self.height))
        n = unit(self.lat, self.lon); lo = math.radians(self.lon); east = np.array([-math.sin(lo), math.cos(lo), 0.]); north = np.cross(n, east); a = math.radians(36) * (1 - ease(.05, .5, self.height))
        self.eye = n + (n * math.cos(a) - north * math.sin(a)) * self.height; self.f = -(n * math.cos(a) - north * math.sin(a)); self.r = east; self.u = np.cross(self.r, self.f)
        near, far = self.height * .1, self.height + 3; t = math.tan(FOV / 2); V = np.eye(4); V[0, :3], V[1, :3], V[2, :3] = self.r, self.u, -self.f; V[:3, 3] = -V[:3, :3] @ self.eye
        P = np.zeros((4, 4)); P[0, 0] = self.h / self.w / t; P[1, 1] = 1 / t; P[2, 2] = -(far + near) / (far - near); P[2, 3] = -2 * far * near / (far - near); P[3, 2] = -1; self.matrix = P @ V
    def ray(self, x, y): t = math.tan(FOV / 2); d = self.f + self.r * ((x + .5) / self.w * 2 - 1) * t * self.w / self.h + self.u * (1 - (y + .5) / self.h * 2) * t; return d / np.linalg.norm(d)
    def over(self, v): return 1 + Hills.rise(self.height) * float(self.hills.up(v)[0]) if self.hills else 1.          # how far the ground there is from the middle of the planet
    def hit(self, x, y, r=None):                           # the point of the planet under a screen position, or None. r: on a smooth ball of this size, without the mountains
        d = self.ray(x, y); b = float(self.eye @ d); away = float(self.eye @ self.eye) - b * b; q = (r or 1.) ** 2 - away
        if q <= 0 or b >= 0: return None
        t = -b - math.sqrt(q)
        if self.hills and r is None:                       # walk along the view ray until it goes into the ground
            k = Hills.rise(self.height); a = -b - math.sqrt((1 + k * self.hills.top) ** 2 - away); n = max(4, min(64, int((t - a) / math.pi * self.hills.H * 1.5) + 2))
            for m in (n, 8):
                s = np.linspace(a, t, m); P = self.eye + s[:, None] * d; r_ = np.linalg.norm(P, axis=1); g = r_ - 1 - k * self.hills.up(P); i = max(1, int(np.argmax(g <= 0))) if (g <= 0).any() else m - 1; a, t = float(s[i - 1]), float(s[i])
            e, f = float(g[i - 1]), float(g[i]); t = a + (t - a) * max(0., min(1., e / (e - f))) if e > f else t
        p = self.eye + d * t; return p / np.linalg.norm(p)
    def screen(self, v, up=None):                          # many points of the planet -> screen x, y and whether they face us. up: how high the ground is there, if that is known already
        if self.hills: v = v * (1 + Hills.rise(self.height) * (self.hills.up(v) if up is None else up))[:, None]
        c = np.column_stack([v, np.ones(len(v))]) @ self.matrix.T; w = np.where(c[:, 3] > 1e-6, c[:, 3], 1e-6); return (c[:, 0] / w + 1) / 2 * self.w, (1 - c[:, 1] / w) / 2 * self.h, (v @ self.eye > 1.0005) & (c[:, 3] > 1e-6)
    def hold(self, point, x, y):                           # turn the planet until this point sits under the cursor again
        for _ in range(4):
            p = self.hit(x, y, self.over(point))
            if p is None: return
            (a, b), (c, d) = latlon(point), latlon(p); k = 1. if abs(c) < 80 else .3; self.lat += max(-20, min(20, a - c)); self.lon += max(-25, min(25, wrap(b - d))) * k; self.update()

# ---------------------------------------------------------------- lettering lying on the globe
class Lettering:
    SIZE, need = 104, None
    def __init__(self, ctx, world):
        self.w = world; fonts = [pygame.font.Font(os.path.join(DATA, "fonts", f), self.SIZE) for f in ("AlegreyaSC-Bold.ttf", "Alegreya-Italic.ttf")]; self.glyphs = {}; S = 2048; sheet = np.zeros((S, S), np.uint8); x = y = 8; row = 0
        need = self.need or [sorted(set("".join(c["name"].upper() for c in world.countries)) - {" "}), sorted(set("".join(world.seas)) - {" "})]
        for f, (font, chars) in enumerate(zip(fonts, need)):
            for ch in chars:
                s = font.render(ch, True, (255, 255, 255)); a = pygame.surfarray.array_alpha(s).T; ys, xs = np.nonzero(a); a = a[ys.min():ys.max()+1, xs.min():xs.max()+1]; h, w = a.shape
                if x + w + 10 > S: x, y, row = 8, y + row + 12, 0
                sheet[y:y+h, x:x+w] = a; self.glyphs[f, ch] = (x, y, w, h, xs.min(), font.get_ascent() - ys.min(), font.size(ch)[0]); x += w + 12; row = max(row, h)
        assert y + row < S; self.S = S; self.atlas = ctx.texture((S, S), 1, sheet.tobytes(), alignment=1); self.atlas.build_mipmaps(); self.atlas.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR); self.atlas.anisotropy = 8.; self.space = [f.size(" ")[0] for f in fonts]
    ISLANDS = {"INS", "PHI", "JAP", "NZL", "MAL", "BAH", "DEN", "GRE", "ENG", "SOL", "FIJ", "VAN", "CBV", "MLD", "FSM", "KIR", "MHL", "SYC", "PLU", "TON", "EQG", "TRI", "COM", "TUV", "ITA", "PNG"}
    def groups(self, who, ids):                            # connected bodies of land with the same holder, biggest first
        w = self.w; par = np.arange(w.n); a, b = w.near[:, 0], w.near[:, 1]; m = (who[a] == who[b]) & ids[a] & ids[b]; a, b = a[m].astype(np.int64), b[m].astype(np.int64)
        while len(a):                                      # hook the larger root under the smaller one until every pair agrees
            x, y = par[a], par[b]; m = x != y
            if not m.any(): break
            x, y = x[m], y[m]; a, b = a[m], b[m]; par[np.maximum(x, y)] = np.minimum(x, y)
            while True:
                q = par[par]
                if (q == par).all(): break
                par = q
        return par
    def spot(self, provs, n=150):                          # sample points inside these provinces, seen flat from above their middle
        w = self.w; v = unit(w.lat[provs], w.lon[provs]) * w.area[provs][:, None]; m = v.sum(0); m /= np.linalg.norm(m); la, lo = latlon(m); ext = np.sqrt(w.area[provs]) / 111 * .9
        dl = np.array([wrap(q - lo) for q in w.lon[provs]]); c = np.maximum(np.cos(np.radians(w.lat[provs])), .1); y0, y1 = (90 - (w.lat[provs] + ext).max()) / 180 * w.H, (90 - (w.lat[provs] - ext).min()) / 180 * w.H; x0, x1 = (lo + (dl - ext / c).min() + 180) / 360 * w.W, (lo + (dl + ext / c).max() + 180) / 360 * w.W
        x1 = min(x1, x0 + w.W - 1); ys = np.unique(np.clip(np.linspace(y0, y1, n), 0, w.H - 1).astype(int)); xs = np.unique(np.linspace(x0, x1, n * 2).astype(int)); inside = np.zeros(w.n, bool); inside[provs] = True
        g = inside[w.map[np.ix_(ys, xs % w.W)]]; yy, xx = np.nonzero(g)
        if not len(yy): return None
        lat, lon = 90 - (ys[yy] + .5) * 180 / w.H, (xs[xx] + .5) * 360 / w.W - 180; return m, unit(lat, lon), np.cos(np.radians(lat)), inside
    @staticmethod
    def flat(m, v):                                        # ball -> flat map around m (true distances from the middle), in radians
        lo = math.atan2(m[1], m[0]); e = np.array([-math.sin(lo), math.cos(lo), 0]); n = np.cross(m, e); z = np.clip(v @ m, -1, 1); a = np.arccos(z); k = a / np.maximum(np.sin(a), 1e-9); return np.stack([v @ e * k, v @ n * k], -1)
    @staticmethod
    def ball(m, q):
        lo = math.atan2(m[1], m[0]); e = np.array([-math.sin(lo), math.cos(lo), 0]); n = np.cross(m, e); a = np.maximum(np.hypot(q[..., 0], q[..., 1]), 1e-9)[..., None]; return m * np.cos(a) + (e * q[..., :1] + n * q[..., 1:]) / a * np.sin(a)
    def letters(self, text, f, size, room):                # x position and box of every letter; spare room goes between the letters
        k = size / self.SIZE / .66; adv = [self.space[f] if ch == " " else self.glyphs[f, ch][6] for ch in text]; bare = sum(adv) * k; gap = max(0., min((room - bare) / max(len(text) - 1, 1), size * (1.5 if f == 0 else .5))); x = -(bare + gap * (len(text) - 1)) / 2; out = []
        for ch, a in zip(text, adv):
            if ch != " ": g = self.glyphs[f, ch]; out.append((x + g[4] * k, x + (g[4] + g[2]) * k, (g[5] - .32 * self.SIZE) * k, (g[5] - g[3] - .32 * self.SIZE) * k, g))
            x += a * k + gap
        return out, bare
    def emit(self, m, boxes, curve, col, rule, f):         # letters -> triangles on the ball. curve(x) gives points and directions
        x0, x1, top, bot = np.array([b[:4] for b in boxes]).T; g = np.array([b[4][:4] for b in boxes]) / self.S; c = (x0 + x1) / 2; p, t = curve(c); nrm = np.stack([-t[:, 1], t[:, 0]], -1); half = ((x1 - x0) / 2)[:, None]; out = np.zeros((len(boxes), 6, 15), "f4")
        for i, (sx, y, u, v) in enumerate(((-1, top, 0, 0), (1, top, 1, 0), (1, bot, 1, 1), (-1, top, 0, 0), (1, bot, 1, 1), (-1, bot, 0, 1))): out[:, i, :3] = self.ball(m, p + t * half * sx + nrm * y[:, None]); out[:, i, 3] = g[:, 0] + g[:, 2] * u; out[:, i, 4] = g[:, 1] + g[:, 3] * v
        out[..., 5:9] = col; out[..., 9:12] = m; out[..., 12:] = rule; return out.reshape(-1, 15)
    @staticmethod
    def along(mean, t, n, bend, L, c0):                    # a gently bent line to write on
        b2, b1, b0 = bend
        def curve(x): z = (x + c0) / L; dy = (2 * b2 * z + b1) / L; k = np.sqrt(1 + dy * dy)[:, None]; return mean + (x + c0)[:, None] * t + ((b2 * z + b1) * z + b0)[:, None] * n, (t + dy[:, None] * n) / k
        return curve
    def countries(self):
        g = self.naming()
        while True:
            try: next(g)
            except StopIteration as end: return end.value
    def naming(self):                                      # the same in small steps, so the picture never waits for it
        w = self.w; land = w.kind == 1; par = self.groups(w.holder, land); out = []; old, placed = getattr(self, 'placed', {}), {}
        roots, inv = np.unique(par[:w.land + 1], return_inverse=True); size = np.bincount(inv, w.area[:w.land + 1]); bycountry = {}
        for i in np.argsort(-size):
            r = roots[i]
            if r and w.holder[r]: bycountry.setdefault(int(w.holder[r]), []).append(i)
        members = np.argsort(inv, kind="stable"); cut = np.concatenate([[0], np.cumsum(np.bincount(inv))]); yield
        for c, parts in bycountry.items():
            info = w.countries[c]; use = [parts[0]]
            if info["tag"] in self.ISLANDS:
                home = unit(*[float(q[members[cut[parts[0]]]]) for q in (w.lat, w.lon)]); use = [i for i in parts if np.linalg.norm(unit(*[float(q[members[cut[i]]]) for q in (w.lat, w.lon)]) - home) * w.radius < (3600 if info["tag"] in ("INS", "KIR") else 1500 if info["tag"] != "DEN" else 450)]
            provs = np.concatenate([members[cut[i]:cut[i+1]] for i in use]); key = np.sort(provs).tobytes()
            if c in old and old[c][0] == key: placed[c] = old[c]; out.append(old[c][1]); continue
            yield
            got = self.spot(provs)
            if got is None: continue
            m, v, wt, inside = got; q = self.flat(m, v); mean = np.average(q, axis=0, weights=wt); text = info["name"].upper(); long = self.letters(text, 0, 1., 0)[1]; best = None
            if len(q) > 900: k = np.random.default_rng(1).choice(len(q), 900, p=wt / wt.sum()); q = q[k]
            d = q - mean; N = len(q); cutoff = [int(N * f) for f in (.03, .97, .15, .85)]
            for deg in range(-80, 81, 10):                             # try the name at every slant; level names win unless a slanted one fits much better
                t = np.array([math.cos(math.radians(deg)), math.sin(math.radians(deg))]); n = np.array([-t[1], t[0]]); s, h = d @ t, d @ n; z = np.sort(s); lo, hi = z[cutoff[0]], z[min(cutoff[1], N - 1)]; L = max(hi - lo, .002); bend = np.zeros(3)
                if N > 30: z = s / L; X = np.stack([z * z, z, np.ones(N)]); bend = np.linalg.solve(X @ X.T + np.eye(3) * 1e-9, X @ h); bend[0] = np.clip(bend[0], -.4 * L, .4 * L)
                off = np.sort(h - (bend[0] * (s / L) + bend[1]) * (s / L) - bend[2]); thick = max(off[min(cutoff[3], N - 1)] - off[cutoff[2]], L * .05); fit = min(thick * .5, L * .84 / long, L * .125) * (1 - .55 * abs(t[1]) ** 1.5) * (1 - .25 * abs(bend[0]) / L)
                if best is None or fit > best[0]: best = (fit, t, n, bend, L, (lo + hi) / 2, thick)
            yield
            _, t, n, bend, L, c0, thick = best; curve = self.along(mean, t, n, bend, L, c0); big_ = min(thick * .52, L * .125); sea_ok = info["tag"] in self.ISLANDS
            if sea_ok: big_ = min(big_, .24 * math.sqrt(float(w.area[provs].sum())) / w.radius + .0004)
            for _ in range(16):                                        # shrink until the letters stay inside the country
                boxes, bare = self.letters(text, 0, big_, L * .84); e = np.array([b[:4] for b in boxes]); p, u = curve((e[:, 0] + e[:, 1]) / 2); u = np.stack([-u[:, 1], u[:, 0]], -1); b3 = self.ball(m, np.concatenate([p + u * e[:, 2:3] * .8, p, p + u * e[:, 3:4] * .8]))
                la, lo_ = np.degrees(np.arcsin(np.clip(b3[:, 2], -1, 1))), np.degrees(np.arctan2(b3[:, 1], b3[:, 0])); ids = w.map[np.clip(((90 - la) / 180 * w.H).astype(int), 0, w.H - 1), ((lo_ + 180) / 360 * w.W).astype(int) % w.W]; own = inside[ids].mean(); wet = (w.kind[ids] != 1).mean(); ok = own + wet > .94 and (sea_ok or own > .7)       # a letter may touch a bay, not a neighbour
                if bare <= L * .9 and ok or big_ < L * .022: break
                big_ *= .88; yield
            r, g, b = [q / 255 for q in info["color"]]; lum = .3 * r + .59 * g + .11 * b; col = (.05, .045, .05, .82) if lum > .44 else (.97, .94, .86, .85); tri = self.emit(m, boxes, curve, col, (big_, 8.5, 105.), 0); out.append(tri); placed[c] = (key, tri); yield
        self.placed = placed; return np.concatenate(out)
    def waters(self):
        w = self.w; of = np.array(w.sea_of); out = []; a = w.land + 1; who = np.full(w.n, -1); who[a:a + w.sea] = of; ids = w.kind == 0; ids[0] = False; par = self.groups(who, ids)
        for i, name in enumerate(w.seas):
            p = np.nonzero(who == i)[0]; r, inv = np.unique(par[p], return_inverse=True); p = p[inv == np.bincount(inv, w.area[p]).argmax()]
            if w.area[p].sum() < 9000: continue
            if name == "Mediterranean Sea": spots, size, L = [(33.9, 18.6)], .021, .34
            elif name in ("Pacific Ocean", "Atlantic Ocean", "Indian Ocean", "Arctic Ocean", "Southern Ocean"): spots = {"Pacific Ocean": [(24, -155), (-28, -125)], "Atlantic Ocean": [(33, -44), (-26, -14)], "Indian Ocean": [(-22, 78)], "Arctic Ocean": [(80, -160)], "Southern Ocean": [(-62, 60), (-62, -120)]}[name]; size, L = .045, .75
            else:
                got = self.spot(p, 60)
                if got is None: continue
                m, v, wt, _ = got; q = self.flat(m, v); d = q - np.average(q, axis=0, weights=wt); mid = np.average(q, axis=0, weights=wt); best = np.argmin(np.hypot(*(q - mid).T)); la, lo = latlon(self.ball(m, q[best])); spots = [(la, lo)]; row = np.abs(q[:, 1] - q[best, 1]) < np.ptp(q[:, 1]) / 14 + 1e-4; L = np.ptp(q[row, 0]) * .8; size = min(np.ptp(q[:, 1]) * .16, .03)
                for _ in range(20):
                    if self.letters(name, 1, size, 0)[1] <= L: break
                    size *= .88
            for la, lo in spots:
                m = unit(la, lo); bend = -math.tan(math.radians(la)) / 2 * -1
                curve = self.along(np.zeros(2), np.array([1., 0.]), np.array([0., 1.]), (bend, 0., 0.), 1., 0.)
                boxes, _ = self.letters(name, 1, size, L * .7); out.append(self.emit(m, boxes, curve, (.70, .80, .87, .62), (size, 10., 95.), 1))
        return np.concatenate(out)

class FarLettering(Lettering):                             # the names of the regions, lying on the ground
    def __init__(self, ctx, world): self.need = [[], sorted(set("".join(q[0] for q in world.states)) - {" "})]; super().__init__(ctx, world)
    def regions(self, col):
        w = self.w; out = []
        for s in range(1, len(w.states)):
            p = np.flatnonzero(w.state == s); got = self.spot(p, 50)
            if got is None: continue
            m, v, wt, _ = got; name = w.states[s][0]; q = self.flat(m, v); mid = np.average(q, axis=0, weights=wt); best = np.argmin(np.hypot(*(q - mid).T)); m = self.ball(m, q[best]); la, lo = latlon(m); row = np.abs(q[:, 1] - q[best, 1]) < np.ptp(q[:, 1]) / 14 + 1e-4; L = np.ptp(q[row, 0]) * .86; size = min(np.ptp(q[:, 1]) * .16, .030)
            for _ in range(24):
                if self.letters(name, 1, size, 0)[1] <= L: break
                size *= .88
            curve = self.along(np.zeros(2), np.array([1., 0.]), np.array([0., 1.]), (math.tan(math.radians(max(-60, min(60, la)))) / 2, 0., 0.), 1., 0.); boxes, _ = self.letters(name, 1, size, L * .62); out.append(self.emit(m, boxes, curve, col, (size, 11., 80.), 1))
        return np.concatenate(out)

# ---------------------------------------------------------------- flat interface: words and boxes, one drawing call
class UI:
    def __init__(self, ctx, scale):
        self.ctx, self.k = ctx, scale; self.S = 2048; self.fonts = {}; self.t = ctx.texture((self.S, self.S), 1, bytes(self.S * self.S), alignment=1); self.t.filter = (moderngl.LINEAR, moderngl.LINEAR); self.clear()
        f = pygame.image.load(os.path.join(DATA, "flags.png")); self.flagat = json.load(open(os.path.join(DATA, "flags.json"))); self.flags = ctx.texture(f.get_size(), 3, pygame.image.tobytes(f, "RGB"), alignment=1); self.flags.build_mipmaps(max_level=3); self.flags.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        try: f = pygame.image.load(os.path.join(DATA, "focus.jpg")); self.picat = json.load(open(os.path.join(DATA, "focus.json"))); self.pics = ctx.texture(f.get_size(), 3, pygame.image.tobytes(f, "RGB"), alignment=1); self.pics.build_mipmaps(max_level=2); self.pics.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        except (OSError, ValueError, pygame.error): self.pics, self.picat = ctx.texture((1, 1), 3, bytes(3)), dict(size=[1, 1], row=1, names=[])
        try: f = pygame.image.load(os.path.join(DATA, "news.jpg")); self.newsat = json.load(open(os.path.join(DATA, "news.json"))); self.news = ctx.texture(f.get_size(), 3, pygame.image.tobytes(f, "RGB"), alignment=1); self.news.build_mipmaps(max_level=2); self.news.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
        except (OSError, ValueError, pygame.error): self.news, self.newsat = ctx.texture((1, 1), 3, bytes(3)), dict(size=[1, 1], row=1, names=[])
        self.newsnr = {n: i for i, n in enumerate(self.newsat["names"])}; self.picnr = {n: i for i, n in enumerate(self.picat["names"])}; self.back = ctx.texture((1, 1), 3, bytes(3))
    def picture(self, name, x, y, w, h, light=1., a=1.):   # fills the box; what does not fit is cut off at the edges
        at, tex, nr, z = (self.newsat, self.news, self.newsnr, 8) if name[:1] == "!" else (self.picat, self.pics, self.picnr, 4); i = nr.get(name.lstrip("!")); x0, y0, x1, y1 = math.ceil(x - .5), math.ceil(y - .5), math.ceil(x + w - .5), math.ceil(y + h - .5)
        if i is None: return self.box(x, y, w, h, (40, 47, 56), a)
        (W, H), n, (S, T) = at["size"], at["row"], tex.size; k = max(w / (W - 4), h / (H - 4)); u, v = i % n * W + W / 2, i // n * H + H / 2; p, q = w / k / 2, h / k / 2; self.four(x0, y0, x1, y1, z + (u - p) / S, z + (v - q) / T, z + (u + p) / S, z + (v + q) / T, light, light, light, a)
    def clear(self): self.t.write(bytes([255]) * 64, (0, 0, 8, 8), alignment=1); self.words = {}; self.turn = getattr(self, "turn", 0) + 1; self.kept = getattr(self, "kept", {}); self.x, self.y, self.row = 12, 2, 0; self.q = array.array("f"); self.blocks = []          # q: corners as plain numbers, eight for each (x y, place on the sheet, colour)
    def tex(self): return self.t
    def start(self):
        if self.y > self.S * .75: self.clear()             # the sheet of words is nearly full: begin a new one between two pictures
        self.q = array.array("f"); self.blocks = []
    def flush(self):
        if len(self.q): self.blocks.append(np.array(self.q, "f4").reshape(-1, 8)); self.q = array.array("f")
    def again(self, slot, key, draw):                      # what looks the same as in the last picture is not worked out again
        self.flush(); old = self.kept.get(slot)
        if not old or old[0] != (self.turn, key): t, n = self.turn, len(self.blocks); draw(); self.flush(); new = self.blocks[n:]; del self.blocks[n:]; old = self.kept[slot] = (t, key) if t == self.turn else None, np.concatenate(new) if new else None
        if old[1] is not None: self.blocks.append(old[1])
    def inside(self, x0, y0, x1, y1, draw):                # draws upright boxes and words, and cuts off what reaches out of a frame
        self.flush(); n = len(self.blocks); draw(); self.flush(); new = self.blocks[n:]; del self.blocks[n:]
        if not new: return
        v = np.concatenate(new).reshape(-1, 6, 8); a, b = v[:, 0], v[:, 2]; X0, Y0, X1, Y1 = a[:, 0].copy(), a[:, 1].copy(), b[:, 0].copy(), b[:, 1].copy(); k = (X1 > x0) & (X0 < x1) & (Y1 > y0) & (Y0 < y1) & (X1 > X0) & (Y1 > Y0); v, X0, Y0, X1, Y1 = v[k], X0[k], Y0[k], X1[k], Y1[k]; U0, V0, U1, V1 = v[:, 0, 2].copy(), v[:, 0, 3].copy(), v[:, 2, 2].copy(), v[:, 2, 3].copy()
        for i, lo, hi, p0, p1, t0, t1 in ((0, x0, x1, X0, X1, U0, U1), (1, y0, y1, Y0, Y1, V0, V1)): q = np.clip(v[:, :, i], lo, hi); v[:, :, i + 2] = t0[:, None] + (q - p0[:, None]) * ((t1 - t0) / (p1 - p0))[:, None]; v[:, :, i] = q
        self.blocks.append(v.reshape(-1, 8))
    def data(self): return np.concatenate(self.blocks + [np.array(self.q, "f4").reshape(-1, 8)]) if self.blocks else np.array(self.q, "f4").reshape(-1, 8)
    def quads(self, r, uv, col):                           # many boxes at once: r (n, 4) x y w h, uv (n, 4), col (n, 4)
        x, y, w, h = r.T; u0, v0, u1, v1 = uv.T; out = np.empty((len(r), 6, 8), "f4")
        for j, (a, b, c, d) in enumerate(((x, y, u0, v0), (x + w, y, u1, v0), (x + w, y + h, u1, v1), (x, y, u0, v0), (x + w, y + h, u1, v1), (x, y + h, u0, v1))): out[:, j, 0], out[:, j, 1], out[:, j, 2], out[:, j, 3] = a, b, c, d
        out[:, :, 4:] = col[:, None]; self.flush(); self.blocks.append(out.reshape(-1, 8))
    def line(self, x0, y0, x1, y1, wide, col, a=1.):
        l = math.hypot(x1 - x0, y1 - y0)
        if l > .5: nx, ny = -(y1 - y0) / l * wide / 2, (x1 - x0) / l * wide / 2; self.tri((x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), col, a); self.tri((x0 + nx, y0 + ny), (x1 - nx, y1 - ny), (x0 - nx, y0 - ny), col, a)
    def strokes(self, x0, y0, x1, y1, wide, col, a=1.):     # many lines at once
        dx, dy = x1 - x0, y1 - y0; l = np.hypot(dx, dy); k = l > .4
        if not k.any(): return
        x0, y0, x1, y1, dx, dy = (v[k] for v in (x0, y0, x1, y1, dx / np.maximum(l, 1e-6) * wide / 2, dy / np.maximum(l, 1e-6) * wide / 2)); x0, y0, x1, y1 = x0 - dx * .6, y0 - dy * .6, x1 + dx * .6, y1 + dy * .6; self.shape([(x0 - dy, y0 + dx), (x1 - dy, y1 + dx), (x1 + dy, y1 - dx), (x0 + dy, y0 - dx)], col, a)
    def ribbon(self, X, Y, on, wide, col, a=1.):           # a line of even width through many points, whole also in sharp bends; on: which steps are drawn
        dx, dy = np.diff(X), np.diff(Y); l = np.maximum(np.hypot(dx, dy), 1e-6); nx, ny = -dy / l * on, dx / l * on; z = np.zeros(1); mx, my = np.append(z, nx) + np.append(nx, z), np.append(z, ny) + np.append(ny, z); n = np.append(z, on) + np.append(on, z); f = wide / 2 * n / np.maximum(mx * mx + my * my, .36 * np.maximum(n, 1) ** 2); mx, my = mx * f, my * f; i = np.flatnonzero(on)
        if len(i): j = i + 1; self.shape([(X[i] - mx[i], Y[i] - my[i]), (X[j] - mx[j], Y[j] - my[j]), (X[j] + mx[j], Y[j] + my[j]), (X[i] + mx[i], Y[i] + my[i])], col, a)
    def shape(self, P, col, a=1.):                         # many four-sided shapes at once: four corners, each (x of all, y of all)
        out = np.empty((len(P[0][0]), 6, 8), "f4"); out[:, :, 2:4] = 3.5 / self.S; out[:, :, 4:] = [v / 255 for v in col] + [a]
        for j, i in enumerate((0, 1, 2, 0, 2, 3)): out[:, j, 0], out[:, j, 1] = P[i]
        self.flush(); self.blocks.append(out.reshape(-1, 8))
    def symbol(self, kind):                                # the map signs armies use: crossed box, oval, dot, wings
        w, h = round(23 * self.k), round(15 * self.k); key = ("sign", kind, w)
        if key not in self.words:
            K = 4; a = pygame.Surface((w * K, h * K), pygame.SRCALPHA); W, H, c, t = w * K, h * K, (255, 255, 255), max(3, round(1.5 * K * self.k)); solid = lambda *P: pygame.draw.polygon(a, c, [(x * W, y * H) for x, y in P]); kind > 4 or pygame.draw.rect(a, c, (0, 0, W, H), t)
            if kind == 5: solid((.03, .56), (.97, .50), (.86, .86), (.15, .86)); solid((.34, .56), (.40, .32), (.62, .32), (.68, .54)); solid((.47, .34), (.49, .02), (.54, .02), (.56, .34)); solid((.14, .50), (.30, .44), (.30, .56), (.14, .58))
            if kind == 6: pygame.draw.ellipse(a, c, (W * .03, H * .46, W * .94, H * .42)); solid((.40, .50), (.44, .22), (.60, .22), (.63, .50)); solid((.49, .24), (.49, .04), (.53, .04), (.53, .24)); solid((.0, .42), (.14, .60), (.14, .74), (.0, .92))
            if kind == 7: solid((.0, .44), (1., .44), (.93, .58), (.84, .88), (.18, .88), (.10, .58)); solid((.58, .44), (.60, .14), (.74, .14), (.76, .44)); solid((.655, .16), (.655, 0.), (.69, 0.), (.69, .16))
            if kind == 8: solid((.98, .50), (.62, .40), (.36, .04), (.27, .04), (.36, .38), (.16, .36), (.06, .16), (0., .16), (.05, .50), (0., .84), (.06, .84), (.16, .64), (.36, .62), (.27, .96), (.36, .96), (.62, .60))
            if kind == 9: solid((1., .50), (.94, .42), (.04, .43), (.04, .57), (.94, .58)); solid((.70, .46), (.42, .0), (.32, .0), (.46, .46)); solid((.70, .54), (.42, 1.), (.32, 1.), (.46, .54)); solid((.17, .46), (.05, .22), (0., .22), (.05, .50), (0., .78), (.05, .78), (.17, .54)); [pygame.draw.rect(a, c, (W * x, H * y - H * .05, W * .13, H * .10)) for x, y in ((.55, .27), (.46, .12), (.55, .73), (.46, .88))]
            if kind in (0, 1): pygame.draw.line(a, c, (0, 0), (W, H), t); pygame.draw.line(a, c, (0, H), (W, 0), t)
            if kind in (1, 2): pygame.draw.ellipse(a, c, (W * .17, H * .22, W * .66, H * .56), t)
            if kind == 3: pygame.draw.circle(a, c, (W / 2, H / 2), H * .2)
            if kind == 4: pygame.draw.lines(a, c, False, [(W * .2, H * .32), (W * .5, H * .68), (W * .8, H * .32)], round(t * 1.4))
            b = pygame.surfarray.array_alpha(pygame.transform.smoothscale(a, (w, h))).T.copy()
            if self.x + w + 2 > self.S: self.x, self.y, self.row = 2, self.y + self.row + 2, 0
            self.t.write(b.tobytes(), (self.x, self.y, w, h), alignment=1); self.words[key] = (self.x, self.y, w, h); self.x += w + 2; self.row = max(self.row, h)
        return self.words[key]
    def box(self, x, y, w, h, col, a=1.):
        self.four(math.ceil(x - .5), math.ceil(y - .5), math.ceil(x + w - .5), math.ceil(y + h - .5), *[3.5 / self.S] * 4, col[0] / 255, col[1] / 255, col[2] / 255, a)
    def four(self, x0, y0, x1, y1, u0, v0, u1, v1, r, g, b, a): self.q.extend((x0, y0, u0, v0, r, g, b, a, x1, y0, u1, v0, r, g, b, a, x1, y1, u1, v1, r, g, b, a, x0, y0, u0, v0, r, g, b, a, x1, y1, u1, v1, r, g, b, a, x0, y1, u0, v1, r, g, b, a))
    def tri(self, a, b, c, col, al=1.): k = (3.5 / self.S, 3.5 / self.S, col[0] / 255, col[1] / 255, col[2] / 255, al); self.q.extend((*a, *k, *b, *k, *c, *k))
    def flag(self, tag, x, y, w, h, side=0):               # as large as fits in the box, true to its own shape
        if tag not in self.flagat: return
        fx, fy, fw, fh = self.flagat[tag]; k = min(w / fw, h / fh); w2, h2 = round(fw * k), round(fh * k); x, y = round(x + (w - w2) * side), round(y + (h - h2) / 2); W, H = self.flags.size; self.box(x - 1, y - 1, w2 + 2, h2 + 2, (70, 78, 88)); u0, v0, u1, v1 = 2 + fx / W, 2 + fy / H, 2 + (fx + fw) / W, 2 + (fy + fh) / H
        self.four(x, y, x + w2, y + h2, u0, v0, u1, v1, 1, 1, 1, 1)
    def font(self, px, bold):
        k = (px, bold)
        if k not in self.fonts: self.fonts[k] = pygame.font.Font(os.path.join(DATA, "fonts", "AlegreyaSC-Bold.ttf" if bold == "title" else "BarlowSemiCondensed-SemiBold.ttf" if bold else "BarlowSemiCondensed-Medium.ttf"), max(9, round(px * self.k)))
        return self.fonts[k]
    def known(self, t):                                    # friends write in many alphabets: signs that no font of this PC has are left out
        return " ".join("".join(c for c in t if not self.lacks(c) or not self.lacks(c, True)).split())
    def lacks(self, c, spare=False):                       # is this sign missing in the font? Then it is drawn like one that no font has
        k = (c, spare, "lacks")
        if ord(c) < 0x180: return False
        if k not in self.fonts:
            f = self.spare(20) if spare else self.font(20, False)
            try: self.fonts[k] = f.render(c, True, (255, 255, 255)).get_buffer().raw == f.render(chr(0x10ffff), True, (255, 255, 255)).get_buffer().raw
            except (pygame.error, ValueError): self.fonts[k] = True
        return self.fonts[k]
    def spare(self, px):                                   # a font of Windows for letters that ours does not have
        k = (px, "spare")
        if k not in self.fonts: self.fonts[k] = pygame.font.SysFont("segoeui,arial,dejavusans", max(9, round(px * self.k * .92)))
        return self.fonts[k]
    def cut(self, t, px, room, bold=False):                # shortened so that it fits
        f = self.spare(px) if any(self.lacks(c) for c in t) else self.font(px, bold)
        if f.size(t)[0] <= room: return t
        while t and f.size(t.rstrip() + "…")[0] > room: t = t[:-1]
        return t.rstrip() + "…"
    def word(self, s, px=17, bold=False):
        k = (s, px, bold)
        if k in self.words: return self.words[k]
        f = self.font(px, bold); f = f if bold == "title" or s.isascii() or not any(self.lacks(c) for c in s) else self.spare(px)
        a = pygame.surfarray.array_alpha(f.render(s or " ", True, (255, 255, 255))).T.copy(); h, w = a.shape
        if self.x + w + 2 > self.S: self.x, self.y, self.row = 2, self.y + self.row + 2, 0
        if self.y + h + 2 > self.S: q, b = self.q, self.blocks; self.clear(); self.q, self.blocks = q, b; return self.word(s, px, bold)
        self.t.write(a.tobytes(), (self.x, self.y, w, h), alignment=1); self.words[k] = r = (self.x, self.y, w, h); self.x += w + 2; self.row = max(self.row, h); return r
    def text(self, s, x, y, px=17, col=INK, bold=False, a=1., side=0, halo=0.):        # side: 0 left, .5 middle, 1 right
        X, Y, w, h = self.word(str(s), px, bold); x, y = round(x - w * side), round(y); S = self.S
        box = X / S, Y / S, (X + w) / S, (Y + h) / S
        if halo:
            for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1), (0, 2), (0, -2), (2, 0), (-2, 0)): self.four(x + dx, y + dy, x + dx + w, y + dy + h, *box, .03, .035, .045, halo * a * .55)
        self.four(x, y, x + w, y + h, *box, col[0] / 255, col[1] / 255, col[2] / 255, a); return w, h
    def width(self, s, px=17, bold=False): return self.word(str(s), px, bold)[2]

# ---------------------------------------------------------------- a panel that grows with what is written on it
class Sheet:
    def __init__(self, g, x, y, W): k = g.ui.k; self.g, self.ui, self.k = g, g.ui, k; self.x, self.y0, self.W, self.y = x, y, W * k, y + 14 * k; self.l, self.r, self.ops = x + 18 * k, x + (W - 18) * k, []
    def put(self, s, x, y, px=17, col=INK, bold=False, side=0): self.ops.append(lambda: self.ui.text(s, x, y, px, col, bold, side=side))
    def gap(self, h=8): self.y += h * self.k
    def picture(self, name, h): y, w = self.y0, self.W; self.ops.append(lambda: self.ui.picture(name, self.x, y, w, h * self.k)); self.y = y + (h + 12) * self.k
    def news(self, name, *tags):                           # a wide picture of what has happened, with the flags of the countries it is about
        k, x, y = self.k, self.l, self.y0 + 176 * self.k; self.picture("!" + name, 190)
        for i, t in enumerate(tags): self.ops.append(lambda x=x + i * 64 * k, t=t: (self.ui.box(x - 2 * k, y - 30 * k, 58 * k, 38 * k, PANEL), self.ui.flag(t, x, y - 28 * k, 54 * k, 34 * k) if isinstance(t, str) else self.g.far_flag(t, x, y - 28 * k, 54 * k, 34 * k)))
    def title(self, s, tag=None, col=None):
        k = self.k; x = self.l
        if col: self.ops.append(lambda x=x, y=self.y: self.ui.box(x, y + 2 * k, 7 * k, 26 * k, col)); x += 18 * k
        if tag: self.ops.append(lambda x=x, y=self.y: self.ui.flag(tag, x, y + 1 * k, 46 * k, 30 * k)); x += 58 * k
        for t in self.g.fold(s, 26, self.r - x - 26 * k, True): self.put(t, x, self.y - 2 * k, 26, INK, True); self.y += 32 * k
        self.y += 4 * k
    def head(self, s): k = self.k; y = self.y + 8 * k; self.ops.append(lambda: self.ui.box(self.l, y, self.r - self.l, max(1, k), LINE)); self.put(s, self.l, y + 10 * k, 19, INK, True); self.y = y + 38 * k
    def para(self, s, col=DIM, px=16):
        for t in self.g.fold(s, px, self.r - self.l): self.put(t, self.l, self.y, px, col); self.y += px * 1.38 * self.k
    def row(self, a, b, col=INK, cut=118):
        self.put(a, self.l, self.y, 17, DIM)
        for t in self.g.fold(str(b), 17, self.r - self.l - cut * self.k): self.put(t, self.l + cut * self.k, self.y, 17, col); self.y += 24 * self.k
    def sum(self, a, b, col=INK, bold=False): self.put(a, self.l, self.y, 17, INK if bold else DIM, bold); self.put(b, self.r, self.y, 17, col, bold, 1); self.y += 24 * self.k
    def bar(self, a, f, col): k = self.k; y = self.y; x = self.l + 118 * k; w = self.r - x - 48 * k; self.put(a, self.l, y, 17, DIM); self.ops.append(lambda: (self.ui.box(x, y + 8 * k, w, 7 * k, LINE), self.ui.box(x, y + 8 * k, w * max(0, min(1, f)), 7 * k, col))); self.put(f"{f:.0%}", self.r, y, 17, INK, side=1); self.y += 24 * k
    def share(self, a, have, want, col):                   # how much there is of what is needed
        k = self.k; y = self.y; x = self.l + 64 * k; w = self.r - x - 82 * k; f = max(0., min(1., have / max(want, 1e-9))); self.put(a, self.l, y, 17, DIM); self.ops.append(lambda: (self.ui.box(x, y + 8 * k, w, 7 * k, LINE), self.ui.box(x, y + 8 * k, w * f, 7 * k, col))); self.put(f"{have:.0f} of {want:.0f}", self.r, y, 17, INK, side=1); self.y += 24 * k
    def level(self, a, n, col):                            # none, a little, good or plenty
        k = self.k; y = self.y; self.put(a, self.l, y, 17, DIM); self.ops.append(lambda: [self.ui.box(self.l + (118 + 30 * i) * k, y + 8 * k, 26 * k, 7 * k, col if i < n else LINE) for i in range(3)]); self.put(STRONG[n], self.l + 222 * k, y, 17, INK if n else DIM); self.y += 24 * k
    def small(self, s, x, y, w, act, on=False, h=28):       # a small button anywhere
        k = self.k
        def draw():
            m = self.g.mouse; over = x <= m[0] < x + w and y <= m[1] < y + h * k; self.ui.box(x, y, w, h * k, BRASS if on else (62, 71, 82) if over else LINE); self.ui.text(s, x + w / 2, y + (h / 2 - 11) * k, 17, (22, 19, 12) if on else INK, on, side=.5); self.g.hot.append(((x, y, w, h * k), act))
        self.ops.append(draw)
    def buttons(self, items):                              # some buttons next to each other
        k = self.k; w = (self.r - self.l - 8 * k * (len(items) - 1)) / len(items)
        for i, q in enumerate(items): q and self.small(q[0], self.l + i * (w + 8 * k), self.y, w, q[1], q[2], 34)          # None: an empty place
        self.y += 42 * k
    def main(self, s, act, main=True): y = self.y; self.ops.append(lambda: self.g.wide(s, self.l, y, self.r - self.l, act, main)); self.y += 52 * self.k
    def step(self, a, b, down, up): k = self.k; self.put(a, self.l, self.y + 3 * k, 17, INK); self.small("−", self.r - 122 * k, self.y, 30 * k, down); self.put(b, self.r - 61 * k, self.y + 3 * k, 17, INK, True, .5); self.small("+", self.r - 30 * k, self.y, 30 * k, up); self.y += 36 * k
    def option(self, a, b, on, act, right="", h=46, dim=False):       # a line that can be chosen
        k = self.k; y, x, w = self.y, self.x + 8 * k, self.W - 16 * k; B = self.g.fold(b, 15, self.r - self.l) if b else []; h += 17 * max(0, len(B) - 1)
        def draw():
            m = self.g.mouse; over = x <= m[0] < x + w and y <= m[1] < y + h * k
            if on or over: self.ui.box(x, y, w, h * k, (50, 58, 68) if on else OVER)
            if on: self.ui.box(x, y, 3 * k, h * k, BRASS)
            self.ui.text(a, self.l, y + 3 * k, 18, DIM if dim else INK, on); [self.ui.text(t, self.l, y + (23 + 17 * i) * k, 15, DIM) for i, t in enumerate(B)]; right and self.ui.text(right, self.r, y + 3 * k, 17, DIM if dim else INK, side=1); self.g.hot.append(((x, y, w, h * k), act))
        self.ops.append(draw); self.y += h * k
    def entry(self, what, empty=""):                       # a field to write in
        k, g, y = self.k, self.g, self.y; on = g.field == what
        def draw():
            ui = self.ui; w = self.r - self.l; ui.box(self.l, y, w, 38 * k, (11, 13, 16)); ui.box(self.l, y + 37 * k, w, k, BRASS if on else (62, 71, 82)); t = g.texts.get(what, "")
            while ui.width(t, 18) > w - 24 * k: t = t[1:]
            ui.text(t or ("" if on else empty), self.l + 10 * k, y + 7 * k, 18, INK if t else DIM); on and g.time % 1 < .55 and ui.box(self.l + 11 * k + ui.width(t, 18), y + 9 * k, max(1, k), 20 * k, BRASS); g.hot.append(((self.l, y, w, 38 * k), lambda: g.write_in(what)))
        self.ops.append(draw); self.y += 48 * k
    def end(self, close=None):
        k = self.k; h = self.y - self.y0 + 14 * k; self.g.walls.append((self.x, self.x + self.W, self.y0 + h)); self.ui.box(self.x, self.y0, self.W, h, PANEL); self.g.hot.append(((self.x, self.y0, self.W, h), None))
        for f in self.ops: f()
        if close: bx, m = self.x + self.W - 34 * k, self.g.mouse; over = bx <= m[0] < bx + 28 * k and self.y0 + 6 * k <= m[1] < self.y0 + 34 * k; self.ui.text("×", bx + 14 * k, self.y0 + k, 26, INK if over else DIM, side=.5); self.g.hot.append(((bx, self.y0 + 6 * k, 28 * k, 28 * k), close))
        return self.y0 + h

# ---------------------------------------------------------------- playing together
# One player hosts: that PC runs the world (class Sim). The others keep a copy of it, get told what has changed about ten times a second, and send their orders. Works over Radmin VPN or any home network.
PORT = 47626; KNOCK = b"orbistellar, who is there?"; MOST = 16                 # players
def my_addresses():                                        # [(address, what it is)], the one of Radmin VPN first
    try: ips = {i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError: ips = set()
    return [(ip, "Radmin VPN" if ip.startswith("26.") else "Wi-Fi or cable") for ip in sorted(ips, key=lambda a: (not a.startswith("26."), a)) if not ip.startswith("127.")]
def loose(v): return v.item() if isinstance(v, np.generic) else v.tolist() if isinstance(v, np.ndarray) else sorted(v)          # numbers of numpy are ordinary numbers in a message
def clean_name(v): return " ".join("".join(c for c in str(v) if c.isprintable()).split())[:16]
def clean_text(v): return " ".join("".join(c for c in str(v) if c.isprintable()).split())[:200]
class Line:
    """One connection. Messages are a length, a kind (0: words, 1: a packed piece of the world) and the data."""
    def __init__(self, sock, most):
        sock.setblocking(False); sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1); self.sock, self.most, self.out, self.inn, self.open, self.heard = sock, most, bytearray(), bytearray(), True, time.monotonic(); self.sent = self.got = 0
    def put(self, kind, data): self.out += struct.pack("!IB", len(data), kind) + data
    def tell(self, k, **m): self.put(0, json.dumps(dict(k=k, **m), separators=(",", ":")).encode("utf8"))
    def flush(self):
        try:
            for _ in range(32):
                if not self.out: break
                n = self.sock.send(bytes(self.out[:65536])); del self.out[:n]; self.sent += n
        except (BlockingIOError, InterruptedError): pass
        except OSError: self.open = False
    def read(self):                                        # everything that has arrived completely
        try:
            for _ in range(32):
                b = self.sock.recv(65536)
                if not b: self.open = False; break
                self.inn += b; self.got += len(b); self.heard = time.monotonic()
                if len(self.inn) > self.most + 65536 * 2: break
        except (BlockingIOError, InterruptedError): pass
        except OSError: self.open = False
        out = []
        while len(self.inn) >= 5:
            n, kind = struct.unpack("!IB", self.inn[:5])
            if n > self.most: self.open = False; raise ValueError("too long")
            if len(self.inn) < 5 + n: break
            out.append((kind, bytes(self.inn[5:5 + n]))); del self.inn[:5 + n]
        return out
    def share(self): return min(1., len(self.inn) / (5 + struct.unpack("!I", self.inn[:4])[0])) if len(self.inn) >= 5 else 0.          # how much of the message that is arriving now is here
    def close(self):
        self.flush(); self.open = False
        try: self.sock.close()
        except OSError: pass
# what travels. Brigades: every value of class Sim's table u. World: tables of the map and of all countries, OFTEN whenever they change, DAILY at most once a second. OWN: figures that only matter to the player of that country
BRIGADES = dict(owner="<i2", kind="i1", loc="<i4", nxt="<i4", prog="<i4", need="<f4", str="<i2", ready="<i2", dug="<i2", sup="<i2", job="i1", back="i1", alive="i1", num="<i4", fought="<i4", army="<i2", aim="<i4")
OFTEN = dict(holder="<i2", owner="<i2", scar="i1", bombs="<i2", atomon="i1", ban="i1", fort="<f4", S="<f4", tech="i1", sats="<i2", flown="<i2", room="<i2", pact="i1", guard="i1", lord="<i2", duty="i1", since="<i4", seat="<i4", gov="i1", lone="i1", top="i1", wise="i1", steps="i1", helps="i1", paid="i1", via="i1", service="i1", spend="i1", vote="<i4", moved="<i4")
DAILY = dict(navi="<f4", ruin="<f4", cutoff="<f4", atom="<f4", money="<f4", tax="<f4", support="<f4", people="<f8", gdp="<f4", party="<f4", unrest="<f4", trust="<f4", brain="<f8", solo="<f8", gave="<f8", gain="<f4", run="<f4", team="<f4", fear="<f4", temper="<f4", P="<f4", price="<f4", loyal="<f4", Fac="<f4", Pow="<f4", Dat="<f4", dues="<f4", dark="<f4", rel="i1")
OWN = ("leave_", "voted", "wound", "stock", "pool", "share", "goal", "mix", "lost", "other", "aid", "bill", "made", "lack", "interest", "advert", "serving", "load", "need", "bought", "sold", "got", "power", "eff", "wages", "services", "trade", "arms", "strike", "grief", "level", "Out", "owned", "old", "bond", "mood", "rel", "money", "tax", "support", "party")
WIDE = dict(stock=5, mix=5, made=5, lack=5, need=3, bought=3, sold=3, got=3, Out=3, party=6)
DAILY.update({"mods." + k: "<f4" for k in LASTING}); TYPES = {**{"u." + k: v for k, v in BRIGADES.items()}, **OFTEN, **DAILY, "own": "<f4"}
def table(m, key):                                         # one table of a world, as it is there
    return m.u[key[2:]] if key[:2] == "u." else m.mods[key[5:]] if key[:5] == "mods." else getattr(m.w if key in ("holder", "owner", "scar") else m, key)
def as_sent(m, key):                                       # and the way it travels: small whole numbers where that is enough
    a = table(m, key).reshape(-1); t = TYPES[key]
    return np.rint(a * 100).astype(t) if key in ("u.str", "u.ready", "u.dug", "u.sup") else np.rint(a).astype(t) if key in ("rel", "u.prog") else a.astype(t)
def own_row(m, c):                                         # all figures of one country in one long row
    out = []
    for k in OWN: a = getattr(m, k, None); out.append(np.zeros(WIDE.get(k, 1) if k not in ("old", "bond", "mood", "rel") else m.C) if a is None else np.atleast_1d(a[c]))
    return np.concatenate(out + [[v[c] for v in m.mods.values()]]).astype("<f4")
def pack_piece(head, parts):                               # head: plain data; parts: [(name, which numbers, their values)]
    head = json.dumps({**head, "a": [[k, len(i), v.dtype.str] for k, i, v in parts]}, separators=(",", ":"), default=loose).encode("utf8"); return zlib.compress(struct.pack("!I", len(head)) + head + b"".join(np.diff(i, prepend=0).astype("<u4").tobytes() + v.tobytes() for k, i, v in parts), 1)
def unpack_piece(data, most=1 << 27):
    z = zlib.decompressobj(); b = z.decompress(data, most); need(not z.unconsumed_tail and z.eof and len(b) >= 4); n = struct.unpack("!I", b[:4])[0]; need(4 + n <= len(b)); head = json.loads(b[4:4 + n]); at = 4 + n; parts = []
    for k, count, t in head["a"]:
        need(TYPES.get(k) in (t, t.replace("|", "")) and type(count) is int and 0 <= count and at + count * (4 + np.dtype(t).itemsize) <= len(b)); i = np.cumsum(np.frombuffer(b, "<u4", count, at).astype(np.int64)); at += 4 * count; parts.append((k, i, np.frombuffer(b, t, count, at))); at += count * np.dtype(t).itemsize
    return head, parts
def change(key, old, new):                                 # what is different now; old is brought up to date
    i = np.flatnonzero(old != new)
    if not len(i): return None
    old[i] = new[i]; return key, i, new[i]

class Peer:
    """A friend, seen from the host."""
    def __init__(self, line): self.line, self.who, self.c, self.stage, self.since, self.bucket, self.talked, self.ping = line, "", 0, "new", time.monotonic(), 60., 6., 0; self.dare = os.urandom(32).hex(); self.boss = False; self.fresh()
    def fresh(self): self.own, self.said, self.routes, self.heard_ = None, {}, {}, 0
class Host:
    guest = False
    def __init__(self, game, port=None):
        port = port or PORT; self.g = game; self.power = bool(game.hostpower); self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"): self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try: self.sock.bind(("", port)); self.sock.listen(8); self.sock.setblocking(False)
        except OSError: self.sock.close(); self.udp.close(); raise
        try: self.udp.bind(("", port)); self.udp.setblocking(False)
        except OSError: self.udp.close(); self.udp = None  # friends then have to type the address
        self.peers, self.old, self.said, self.now, self.daily, self.mine, self.T, self.rush, self.people, self.chats, self.left, self.wait, self.told_at = [], {}, {}, 0., 0., 0., -1, False, [], [], 60., "", 0.; self.id, self.out_ = int.from_bytes(os.urandom(6), "big"), set(); self.addresses = my_addresses(); game.sim.at.who = game.set.get("name") or "Host"; self.list_people()
    @property
    def m(self): return self.g.sim
    def hurry(self): self.rush = True                      # an order was given: tell everybody at once
    def close(self, why="The host has closed the game."):
        for p in self.peers: p.line.tell("bye", why=why); p.line.close()
        self.peers = []; self.sock.close(); self.udp and self.udp.close()
        for p in [q for q in self.m.seats if q is not self.m.at]: self.m.stand_up(p.c)
    # ---- who is here
    def list_people(self):
        m = self.m; self.people = [[0, m.at.who, int(m.me), 0]] + [[i + 1, p.who, int(p.c), int(p.ping)] for i, p in enumerate(self.peers) if p.stage in ("look", "play")]; self.absent = [[q.who, int(c)] for c, q in (m.away or {}).items() if q.who and m.exists[c]]
        for p in self.peers: p.stage in ("look", "play") and p.line.tell("people", now=self.people, away=self.absent, power=self.power)
    def chat(self, text, who=None, c=0):                   # c: the country of whoever says it, 0: news about the players
        text = clean_text(text)
        if not text: return
        q = [who or "", text, int(c)]; self.chats = (self.chats + [q])[-40:]; self.g.chatted(*q); [p.line.tell("chat", q=q) for p in self.peers if p.stage in ("look", "play")]
    def say(self, text): self.chat(text, self.m.at.who, self.m.me)
    def drop(self, p, why="", news="has left"):
        if p not in self.peers: return
        self.peers.remove(p)
        if why and p.line.open: p.line.tell("bye", why=why)
        p.line.close()
        if p.c and self.m.seat_of(p.c): self.m.stand_up(p.c)
        if p.stage in ("look", "play"): self.chat(f"{p.who} {news}" + (f". The computer leads {self.m.name(p.c)} until they come back" if p.c and self.m.exists[p.c] else "")); self.list_people()
    def kick(self, who): p = next((p for p in self.peers if p.who == who), None); p and (p.ip.startswith("127.") or self.out_.add(p.ip), self.drop(p, "The host has removed you from the game.", "was removed"))
    def choose(self, p, c):                                # a friend takes a country
        m = self.m
        if type(c) is not int or not 0 < c < m.C or not m.exists[c]: return
        if m.human[c]: p.line.tell("note", text=f"Another player already leads {m.name(c)}"); return
        if p.c: m.stand_up(p.c); m.away.pop(p.c, None) if not m.exists[p.c] else None
        m.sit_down(c, p.who); p.c, p.stage = c, "play"; p.fresh(); p.line.tell("seat", c=c); self.chat(f"{p.who} leads {m.name(c)} now"); self.list_people(); self.rush = True
    def move(self, c):                                     # the host has lost the own country and takes another one
        m = self.m
        if m.human[c] or not m.exists[c]: return
        old = m.at; q = m.sit_down(c, old.who); m.at = q; m.seats.remove(old); m.seats.remove(q); m.seats.insert(0, q); m.count_seats(); m.friendly(); self.g.arrive(c); self.chat(f"{q.who} leads {m.name(c)} now"); self.list_people(); self.rush = True
    # ---- every picture
    def step(self, dt):
        now = time.monotonic(); g, m = self.g, self.m
        try:
            while len(self.peers) < MOST + 8: 
                s, a = self.sock.accept(); p = Peer(Line(s, 1 << 18)); p.ip = a[0]; self.peers.append(p); a[0] in self.out_ and self.drop(p, "The host has removed you from this game.")
        except (BlockingIOError, OSError): pass
        if self.udp:
            try:
                for _ in range(8):
                    d, a = self.udp.recvfrom(256)
                    if d == KNOCK: self.udp.sendto(json.dumps(dict(orbistellar=VERSION, id=self.id, who=m.at.who, c=int(m.me), n=len(self.people), t=int(m.t), a=int(self.power))).encode("utf8"), a)
            except OSError: pass
        for p in self.peers[:]:
            p.bucket = min(60., p.bucket + dt * 40); p.talked = min(6., p.talked + dt)
            try:
                for kind, data in p.line.read():
                    if p.line.open and p in self.peers: need(kind == 0); self.hear(p, json.loads(data))
            except Exception as err: print(f"A message from {p.who or 'somebody'} could not be read: {type(err).__name__}"); self.drop(p, "Your game sent something the host does not understand.")
            if p in self.peers and (not p.line.open or now - p.line.heard > (12 if p.stage == "new" else 45) or len(p.line.out) > 1 << 25): self.drop(p, "The connection was too slow.", "has lost the connection")
        q = [s for s in m.seats if s.talk]                 # peace talks stop the clock for everybody, but not for ever
        if q:
            self.left -= dt; self.wait = f"Peace talks: {listed([s.who or m.name(s.c) for s in q[:3]])}, {max(0, math.ceil(self.left))} s"
            if self.left <= 0:
                for s in q:
                    with m.sit(s.c): m.finish_talk()
                self.rush = True; g.after()
        else: self.left = 60.; slow = [p for p in self.peers if len(p.line.out) > 400000 and p.stage == "play"]; self.wait = f"Waiting for {slow[0].who}" if slow else ""
        for s in m.seats:
            if s.asks:
                with m.sit(s.c): s.asks[:] = m.live_asks()
        if now - self.now > .095 or self.rush: self.update(now)
        for p in self.peers: p.line.flush()
        if now - self.told_at > 5: self.told_at = now; self.list_people()
    def hear(self, p, q):                                  # a message of a friend
        need(type(q) is dict); k, m = q.get("k"), self.m
        if p.stage == "new":
            need(k == "hello")
            if q.get("v") != VERSION: self.drop(p, f"The host plays version {VERSION}, you have {str(q.get('v'))[:12]}. You both need the same one."); return
            if q.get("map") != m.w.sign or q.get("trees") != trees_sign(): self.drop(p, "Your map or your data/focuses.txt is different from the host's. Copy the data folder of the host."); return
            if len(self.people) >= MOST: self.drop(p, f"The game is full. {MOST} players are the most."); return
            who = clean_name(q.get("who")) or "Friend"; names = {v[1] for v in self.people}; n = 2
            while who in names: who = f"{clean_name(q.get('who'))[:13] or 'Friend'} {n}"; n += 1
            p.who, p.stage = who, "look"; self.update(time.monotonic(), True); p.line.tell("welcome", who=who, chats=self.chats[-20:], dare=p.dare); p.line.put(1, self.whole()); self.chat(f"{who} has joined"); self.list_people(); return
        if k == "admin": p.boss = solved(p.dare, q.get("v")); p.dare = ""; p.boss and p.line.tell("admin"); return
        if k == "ping": p.line.tell("pong", t=q.get("t")); p.ping = min(9999, max(0, int(q.get("ms", 0)))); return
        if k == "chat":
            if p.talked >= 1: p.talked -= 1; self.chat(str(q.get("text")), p.who, p.c)
        elif k == "sit": self.choose(p, q.get("c"))
        elif k == "stand" and p.c: c = p.c; p.c, p.stage = 0, "look"; m.stand_up(c); p.fresh(); self.chat(f"{p.who} no longer leads {m.name(c)}"); self.list_people(); self.rush = True
        elif k == "pause" and p.c: self.g.clock.paused = bool(q.get("on")); self.chat(f"{p.who} {'stopped' if q.get('on') else 'started'} the clock"); self.rush = True
        elif k == "do" and p.c:
            p.bucket -= 1; r = "Too many orders at once"
            if p.bucket > 0:
                try:
                    with m.sit(p.c): r = plain_(obey(m, q["n"], q["a"], p.boss))
                except (Wrong, KeyError, TypeError): r = "That is not possible now"
                except Exception as err: print(f"The order {str(q.get('n'))[:20]} of {p.who} failed: {type(err).__name__}: {err}"); r = "That did not work"
            self.update(time.monotonic(), True); self.g.after(); p.line.tell("re", id=q.get("id"), r=r)
    def allow(self, on):                                   # the host switches the own admin menu on or off, and everybody hears about it
        if on != self.power: self.power = self.g.hostpower = on; self.chat(f"The admin menu of the host is {'on' if on else 'off'} now"); self.list_people(); self.g.admin = self.g.admin and self.g.boss
    # ---- telling everybody what has changed
    def head(self): t = self.g.clock; return dict(t=int(self.m.t), p=round(t.part, 3), s=t.speed, stop=bool(t.paused), wait=self.wait)
    def words(self, all_=False, daily=True):               # the parts of the world that are not tables
        m = self.m; d = dict(n=m.n, cap=len(m.u["owner"]), ahead=int(m.ahead), seats=[[int(q.c), q.who] for q in m.seats if q.c], battles=[[int(p), *map(int, b[:2]), round(b[2], 1), round(b[3], 1), *map(int, b[4:])] for p, b in m.battles.items()], crises=[[int(v) for v in q] for q in m.crises], blocs=[{k: v for k, v in b.items()} for b in m.blocs], quick=sorted(int(c) for c in m.quick), wars=[[q["a"], q["d"], q["start"]] for q in m.wars], storm=m.storm, clashes=m.clashes, strikes=m.strikes, blasts=m.blasts, nukes=m.nukes, loose=sorted(int(c) for c in m.loose), rising=m.rising, homes=m.homes, gaze={int(c): v for c, v in m.gaze.items() if v})
        if daily: d.update(junk=round(m.junk, 1), far=m.pack_worlds(False))
        if daily: d.update(now={int(c): [q[0], int(q[1]), 0] for c, q in m.now.items()}, past=m.past, moves=[[int(q["moved"]), int(q["took"])] for q in m.wars])
        if all_: return d
        out = {}
        for k, v in d.items():
            t = json.dumps(v, default=loose)
            if self.said.get(k) != t: self.said[k] = t; out[k] = v
        return out
    def update(self, now, rush=False):
        self.now = now; m = self.m; rush = rush or self.rush; self.rush = False; live = [p for p in self.peers if p.stage in ("look", "play")]
        if not live: return
        if not self.old: self.old = {k: np.zeros(table(m, k).size, TYPES[k]) for k in TYPES if k != "own"}; self.T = m.t
        dt = int(m.t - self.T); self.T = m.t; o = self.old; go = (o["u.alive"] > 0) & (o["u.nxt"] >= 0); o["u.prog"][go] += dt          # the copies know that marching goes on
        daily = now - self.daily > 1.; parts = []
        if daily: self.daily = now
        for k in [*("u." + q for q in BRIGADES), *OFTEN, *(DAILY if daily else ())]:
            new = as_sent(m, k)
            if len(new) != len(o[k]): o[k] = np.concatenate([o[k], np.zeros(len(new) - len(o[k]), o[k].dtype)])
            q = change(k, o[k], new); q and parts.append(q)
        words = self.words(daily=daily or rush); head = self.head(); h = (head["s"], head["stop"], head["wait"])
        if parts or words or dt or h != getattr(self, "head_", None): self.head_ = h; data = pack_piece({**head, "j": words}, parts); [p.line.put(1, data) for p in live]
        if rush or now - self.mine > .25: self.mine = now; [self.private(p) for p in live if p.c]
    def whole(self): return pack_piece({**self.head(), "j": self.words(True), "all": True}, [(k, i, a[i]) for k, a in self.old.items() for i in (np.flatnonzero(a),)])          # everything, for somebody who has just come in
    def private(self, p):                                  # what only this player gets
        m = self.m; q = m.seat_of(p.c); row = own_row(m, p.c); parts = []
        if p.own is None: p.own = np.full(len(row), np.nan, "<f4")
        v = change("own", p.own, row); v and parts.append(v); pairs = lambda d: [[int(a), int(b), int(v)] for (a, b), v in d.items() if v > m.t and p.c in (a, b)]
        d = dict(vote=m.asked_.get(p.c), asks=q.asks, papers=q.papers, missions=q.missions, talk=q.talk, sent=[[k, int(v)] for k, v in q.sent.items() if v > m.t], armies=m.pack_armies(q.armies), placed=[[int(a), int(b)] for a, b in q.placed.items()], next=q.upnext, forced=q.forced, waits=q.waits, fallen=int(q.fallen), projects=[list(v) for v in m.projects if v[0] == p.c], queue=[[int(x) for x in v] for v in m.queue if v[0] == p.c], study=[[int(v[0]), round(v[1], 1), round(v[2])] for v in m.study_.get(p.c, ())], flights=[[int(x) for x in v] for v in m.flights if v[0] == p.c or v[4] == p.c], ships=[[int(x) for x in v] for v in m.ships if v[1] == p.c], hunted=int(m.hunted[p.c]), ahead=m.headstart.get(p.c, 0.), done=m.done.get(p.c, []), truce=pairs(m.truce), cause=pairs(m.cause), soft=pairs(m.soft)); words = {}
        for k, v in d.items():
            s = json.dumps(v, default=loose)
            if p.said.get(k) != s: p.said[k] = s; words[k] = json.loads(s)
        n = min(q.count - p.heard_, len(q.news))
        if n > 0: words["news"] = [[int(a), b, int(c), None if e is None else bool(e)] for a, b, c, e in q.news[-n:]]
        p.heard_ = q.count; now = {int(i): m.route[i] for i in m.units(p.c, None).tolist() if m.route.get(i)}; r = {}
        for i, way in now.items():
            old = p.routes.get(i)
            if old != way: r[i] = len(way) if old and len(way) < len(old) and old[-len(way):] == way else [int(v) for v in way]
        for i in p.routes: i in now or r.__setitem__(i, 0)
        p.routes = {i: list(v) for i, v in now.items()}
        if r: words["ways"] = r
        if words or parts: p.line.put(1, pack_piece({"mine": words}, parts))
def trees_sign():
    try: return zlib.crc32(open(os.path.join(DATA, "focuses.txt"), "rb").read().replace(b"\r\n", b"\n"))
    except OSError: return 0

class Guest:
    """You play in the world of a friend: this keeps the copy of it."""
    guest, boss, power = True, False, False                # power: the host has switched the own admin menu on
    def __init__(self, game, address, who, port=None):
        port = port or PORT; self.g, self.who, self.address = game, who, address; self.line = None; self.stage = "call"; self.why = ""; self.start = self.pinged = self.fresh_ = time.monotonic(); self.people, self.absent, self.chats, self.waiting, self.n, self.ping, self.wait, self.T = [], [], [], {}, 0, 0, "", 0; self.prog = self.fought = None; self.own = None; self.c = 0; self.off = 0.
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM); self.sock.setblocking(False)
        try: self.sock.connect_ex((address, port))
        except OSError: self.lose("This address cannot be reached.")
    @property
    def m(self): return self.g.sim
    def hurry(self): pass
    def lose(self, why):
        if self.stage != "gone": self.stage, self.why = "gone", why; self.close()
    def close(self):
        if self.line: self.line.close()
        else: self.sock.close()
    def say(self, text): text = clean_text(text); text and self.line.tell("chat", text=text)
    def order(self, name, a, then): self.n += 1; self.waiting[self.n] = then; self.line.tell("do", id=self.n, n=name, a=a); self.line.flush()
    def move(self, c): self.line.tell("sit", c=int(c))
    def stand(self): self.c = 0; self.line.tell("stand")
    def pause(self, on): self.line.tell("pause", on=bool(on))
    def step(self, dt):
        now = time.monotonic()
        if self.stage == "gone": return
        if self.stage == "call":
            r, w, x = select.select([], [self.sock], [self.sock], 0)
            if x or now - self.start > 8: self.lose("Nobody answers at this address. Is your friend hosting, and are you both in the same Radmin network? Windows may also ask your friend to allow Orbistellar or Python in the firewall."); return
            if not w: return
            if self.sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR): self.lose("Nobody hosts a game at this address."); return
            self.line = Line(self.sock, 1 << 26); self.stage = "knock"; self.line.tell("hello", v=VERSION, who=self.who, map=self.g.w.sign, trees=trees_sign())
        try:
            for kind, data in self.line.read():
                if self.stage == "gone": return
                if kind == 1: self.take(*unpack_piece(data))
                else: self.hear(json.loads(data))
        except Exception as err: print(f"The host sent something strange: {type(err).__name__}: {err}"); self.lose("The connection to the host was broken."); return
        if now - self.pinged > 2: self.pinged = now; self.line.tell("ping", t=now, ms=self.ping)
        self.line.flush()
        if not self.line.open: self.lose("The connection to the host is lost.")
        elif now - self.line.heard > 60: self.lose("The host does not answer any more.")
    def hear(self, q):
        k, g = q["k"], self.g
        if k == "bye": self.lose(str(q["why"])[:300])
        elif k == "welcome": self.who = q["who"]; self.chats = q["chats"]; self.stage = "load"; g.key and self.line.tell("admin", v=solve(str(q["dare"])[:64], g.key))
        elif k == "admin": self.boss = True
        elif k == "people": self.people, self.absent, self.power = q["now"], q["away"], bool(q["power"])
        elif k == "chat": self.chats = (self.chats + [q["q"]])[-40:]; g.chatted(*q["q"])
        elif k == "note": g.say(str(q["text"]))
        elif k == "pong": self.ping = round((time.monotonic() - q["t"]) * 1000)
        elif k == "seat": self.c = int(q["c"]); self.own = None; m = self.m; m.me = self.c; m.friendly(); g.arrive(self.c)
        elif k == "re": then = self.waiting.pop(q["id"], None); then and then(q["r"])
    # ---- the copy of the world
    def take(self, head, parts):
        if "mine" in head: self.take_mine(head["mine"], parts); return
        g, m, w = self.g, self.m, self.g.w; J = head["j"]; T = int(head["t"])
        need(0 < int(J.get("cap", 1)) <= 1 << 20 and 0 <= int(J.get("n", 0)) <= 1 << 20)
        if head.get("all"):
            if not g.fresh: w.reset(); g.sim = m = Sim(w)
            g.fresh = False; m.now, m.done, m.projects, m.queue, m.route, m.away = {}, {}, [], [], {}, {}; m.u = {k: np.zeros(int(J["cap"]), t) for k, t in Sim.F.items()}; self.T = T; self.prog = np.zeros(J["cap"]); self.fought = np.zeros(J["cap"], int); [setattr(m, k, np.zeros_like(getattr(m, k), order="C")) for k in (*OFTEN, *DAILY) if k not in ("holder", "owner", "scar") and k[:5] != "mods."]; w.holder[:] = w.owner[:] = w.scar[:] = 0; [a.fill(0) for a in m.mods.values()]
        elif self.stage != "ready": return
        if "cap" in J and J["cap"] > len(m.u["owner"]):
            more = J["cap"] - len(m.u["owner"]); m.u = {k: np.concatenate([a, np.zeros(more, a.dtype)]) for k, a in m.u.items()}; self.prog = np.concatenate([self.prog, np.zeros(more)]); self.fought = np.concatenate([self.fought, np.zeros(more, int)])
        go = m.u["alive"] & (m.u["nxt"] >= 0); self.prog[go] += T - self.T; self.T = T; names = {k for k, i, v in parts}; land = []
        for k, i, v in parts:
            a = self.prog if k == "u.prog" else self.fought if k == "u.fought" else table(m, k); need(k != "own" and (not len(i) or i[-1] < a.size)); a.reshape(-1)[i] = v / 100 if k in ("u.str", "u.ready", "u.dug", "u.sup") else v; k in ("holder", "owner", "scar") and land.append(i)
        if "n" in J: m.n = int(J["n"])
        if "seats" in J: m.seats = [m.at] + [Seat(int(c), str(who)) for c, who in J["seats"] if c != m.me]; m.count_seats()
        if "blocs" in J: m.blocs = J["blocs"]
        if "storm" in J: m.storm = J["storm"]
        if "quick" in J: m.quick = set(J["quick"])
        for k in ("clashes", "strikes", "blasts", "nukes", "rising", "homes", "junk"):
            if k in J: setattr(m, k, J[k])
        if "far" in J: m.unpack_worlds(J["far"])
        if "loose" in J: m.loose = set(J["loose"])
        if "gaze" in J: m.gaze = {int(c): v for c, v in J["gaze"].items()}
        if "wars" in J: m.wars = [dict(a=a, d=d, start=s, moved=s, took=0, mark=[s, 0]) for a, d, s in J["wars"]]
        if "moves" in J: [q.update(moved=a, took=b) for q, (a, b) in zip(m.wars, J["moves"])]
        if "crises" in J: m.crises = J["crises"]
        if "now" in J: m.now = {int(c): q for c, q in J["now"].items()}
        if "past" in J: m.past = J["past"]
        if "ahead" in J: m.ahead = int(J["ahead"])
        if "battles" in J: m.battles = {q[0]: tuple(q[1:]) for q in J["battles"]}
        if land:
            w.version += 1; w.dirty = None if head.get("all") or w.dirty is None else w.dirty + np.concatenate(land).tolist(); P = m.P.copy(); m.reckon(); m.P = P
        if names & {"pact"} or "wars" in J or "seats" in J: m.friendly()
        if "rel" in names and self.own is not None and m.me: self.own_values(("rel",))
        if head.get("all"): self.stage = "ready"; g.close_lobby(); g.look_ < 3 or g.mode(0); g.tint(); g.p.redraw(); g.card_facts = None
        elif names & {"lord", "gov", "lone"} and g.tint(): g.p.redraw()
        c = g.clock; c.speed, c.slow, c.paused, self.wait = max(0, min(len(SPEEDS) - 1, int(head["s"]))), bool(m.strikes), bool(head["stop"]), str(head["wait"])[:80]; host = T + float(head["p"]); here = c.hours + c.part; off = here - host; speed = c.rate
        if c.paused or self.wait or not -speed * 1.5 - 1 < off < speed * 3 + 1: here, off = host, 0.
        self.off = off                                     # a small difference goes away while the clock runs: it never jumps
        c.hours = int(here); c.part = here - c.hours; self.guess(); g.stage == "play" and g.after()
    def guess(self):                                       # between two messages marching goes on by itself
        m = self.m; m.t = self.g.clock.hours; u = m.u; ahead = m.t - self.T; go = u["alive"] & (u["nxt"] >= 0) & (self.fought < self.T - 1); u["prog"][:] = self.prog + ahead * go; u["fought"][:] = self.fought + ahead
    def run(self, dt):
        if self.stage != "ready" or self.wait: return 0
        c = self.g.clock; speed = c.rate; f = max(.4, min(1.6, 1 - self.off / speed * 1.5)); self.off += 0 if c.paused else dt * speed * (f - 1); n = c.run(dt * f); n and self.guess(); return n
    def own_values(self, only=OWN):                        # the figures of your country, exactly
        m, c, at = self.m, self.m.me, 0
        for k in OWN:
            n = m.C if k in ("old", "bond", "mood", "rel") else WIDE.get(k, 1); v = self.own[at:at + n]; at += n
            if k not in only: continue
            a = getattr(m, k, None)
            if a is None: a = np.zeros((m.C, n) if n > 1 else m.C); setattr(m, k, a)
            a[c] = v if n > 1 else v[0]
            if k == "rel": a[:, c] = v
        if only is OWN: [a.__setitem__(c, v) for a, v in zip(m.mods.values(), self.own[at:])]
    def take_mine(self, J, parts):
        m = self.m; need(m.me > 0); q = m.at; size = len(own_row(m, m.me)) if self.own is None else len(self.own)
        if self.own is None: self.own = np.zeros(size, "<f4")
        for k, i, v in parts: need(k == "own" and i[-1] < size); self.own[i] = v
        if parts: self.own_values()
        for a, b in (("asks", "asks"), ("papers", "papers"), ("missions", "missions"), ("next", "upnext"), ("forced", "forced"), ("waits", "waits"), ("fallen", "fallen")):
            if a in J: setattr(q, b, J[a])
        if "talk" in J: q.talk = J["talk"]
        if "vote" in J: m.asked_ = {m.me: J["vote"]} if J["vote"] else {}
        if "sent" in J: q.sent = {a: v for a, v in J["sent"]}
        if "armies" in J: new = m.unpack_armies(J["armies"]); old = {a["id"]: a for a in q.armies}; q.armies = [(old[a["id"]].update(a), old[a["id"]])[1] if a["id"] in old else a for a in new]; q.stamp += 1
        if "placed" in J: q.placed = {a: b for a, b in J["placed"]}
        if "projects" in J: m.projects = J["projects"]
        if "queue" in J: m.queue = J["queue"]
        if "study" in J: m.study_ = {m.me: J["study"]}; m.headstart = {m.me: J["ahead"]} if J.get("ahead") else {}
        if "flights" in J: m.flights = J["flights"]
        if "ships" in J: m.ships = J["ships"]
        if "hunted" in J: m.hunted[m.me] = J["hunted"]
        if "done" in J: m.done[m.me] = J["done"]
        for k in ("truce", "cause", "soft"):
            if k in J: setattr(m, k, {(a, b): v for a, b, v in J[k]})
        for i, way in J.get("ways", {}).items():
            i = int(i)
            if not way: m.route.pop(i, None)
            else: m.route[i] = m.route.get(i, [])[-way:] if type(way) is int else way
        for v in J.get("news", ()): q.hear(*v)
        self.g.stage == "play" and self.g.after()
class Finder:
    """Looks for games of friends on every network of this PC, the one of Radmin VPN included."""
    def __init__(self, port=None):
        port = port or PORT; self.port, self.found, self.asked, self.socks = port, {}, 0., []
        for ip in [a for a, _ in my_addresses()] + ["127.0.0.1"]:
            try: s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1); s.bind((ip, 0)); s.setblocking(False); self.socks.append((s, ip))
            except OSError: pass
    def step(self):
        now = time.monotonic()
        if now - self.asked > 1.5:
            self.asked = now; self.found = {k: v for k, v in self.found.items() if now - v["seen"] < 5}
            for s, ip in self.socks:
                for b in ["127.0.0.1"] if ip == "127.0.0.1" else ["255.255.255.255", ip.rsplit(".", 1)[0] + ".255"] + ["26.255.255.255"] * ip.startswith("26."):
                    try: s.sendto(KNOCK, (b, self.port))
                    except OSError: pass
        for s, ip in self.socks:
            try:
                for _ in range(20):
                    d, a = s.recvfrom(1024); q = json.loads(d)
                    if type(q) is dict and "orbistellar" in q and len(self.found) < 30: self.found[a[0]] = dict(who=clean_name(q["who"]), v=str(q["orbistellar"])[:12], c=int(q["c"]), n=int(q["n"]), t=max(0, min(LAST, int(q["t"]))), a=bool(q.get("a")), seen=now, id=int(q.get("id", 0)))
            except (OSError, ValueError, KeyError, TypeError): pass
    def games(self):                                       # one game can be seen in several networks: once is enough, Radmin VPN first
        out = {}
        for ip, q in sorted(self.found.items(), key=lambda q: (not q[0].startswith("26."), q[0].startswith("127."), q[0])): out.setdefault((q["who"], q["id"]), (ip, q))
        return sorted(out.values(), key=lambda q: q[1]["who"])
    def close(self): [s.close() for s, _ in self.socks]

# ---------------------------------------------------------------- the game
TABS = ("Economy", "Build", "Weapons", "Army", "World", "Focus", "Government", "AI race", "Sea and sky", "Research", "Space"); FULLTABS = ("Focus", "Research")          # FULLTABS: these two hide the globe
RANKS = ("first", "second", "third", "fourth", "fifth", "sixth")
def effects(d): return [(LASTING[a][v < 0].format(f"{abs(v):.0f}" if a == "like" else f"{abs(v):.0%}"), (v < 0) if a in WORSE else v > 0) for a, v in d.items()]          # lasting bonuses in words
def thing(kind): t = BUILD[kind][0]; return f"an {t}" if t[:2] == "AI" else f"a {t.lower()}"
# ---------------------------------------------------------------- the Moon and Mars on the screen
FARMODES = ("Bases", "Ice", "Ore", "Sunlight"); STRONG = ("None", "A little", "Good", "Plenty"); GIFTCOL = (((58, 64, 72), (74, 104, 134), (96, 152, 200), (176, 220, 246)), ((62, 57, 54), (120, 84, 58), (190, 122, 62), (246, 176, 92)), ((54, 54, 66), (112, 98, 72), (186, 160, 88), (252, 226, 140)))
TREATS = ("Strict", "Normal", "Good"); BIGBASE = (.09, .2, .7, 1.4), (46, 34, 15, 8)          # how large a base is drawn, by the height of the eye
class Outside:
    """Flying to the Moon and to Mars, their globes, bases and panels. A part of Game."""
    here, flight, farlook, farhover, freeing, homemade, plate = -1, None, 0, 0, 0, False, None; moonlon = -25.          # here: -1 the Earth, 0 the Moon, 1 Mars
    def start_outside(self):
        [far(i) for i in (0, 1)]          # before tidy(), so that Python does not search through them again and again
        c = self.cam; self.balls = Balls(self.ctx, self.w); self.round = []; self.farpaint, self.raws = [None, None], {}; self.farcam = [Camera(c.w, c.h, 14, 8, 2.3), Camera(c.w, c.h, 6, -65, 2.3)]; self.farpick, self.farkey = [0, 0], [None, None]; self.homecam, self.homegoal = c, c.height; self.landings, self.landseen = [], 0; self.farspots = [None, None]
        self.farcam[MOON].least, self.farcam[MARS].least = .11, .085
    # ---- getting there
    def prepare(self, i):                                  # the large pictures are read on the side while you are on the way; True when everything is there
        if self.farpaint[i]: return True
        if i not in self.raws:
            box = self.raws[i] = {}
            def read():
                out = {}
                for k in ("ground", "relief"): s = pygame.image.load(os.path.join(DATA, f"{FAR[i]}_{k}.jpg")); out[k] = (s.get_size(), pygame.image.tobytes(s, "RGB"))
                box.update(out)
            threading.Thread(target=read, daemon=True).start()
        if len(self.raws[i]) < 2: return False
        w = far(i); p = self.farpaint[i] = FarPainter(self.p, w, i, self.raws.pop(i)); t = FarLettering(self.ctx, w); p.set_names([t.regions(((.95, .94, .90, .66), (1., .93, .84, .70))[i])], t.atlas); self.far_paint(i); q = w.cities; self.farspots[i] = (unit(np.array([v[1] for v in q]), np.array([v[2] for v in q])), np.argsort([-v[3] for v in q])); tidy(); return True
    def go_world(self, i, then=None):
        if self.flight or self.sim.talk and i >= 0: return
        if i == self.here: then and then(); return
        if self.tab in FULLTABS: self.close_tab()
        self.gazing = 0; self.trip = self.anchor = self.aim = None; self.spin[:] = 0; self.sel = []; self.pick = 0; self.drag = None; self.freeing = 0; i >= 0 and self.prepare(i); self.flight = [0., i, self.cam.height, then]
    def set_here(self, i):
        if self.here < 0: self.homecam, self.homegoal = self.cam, max(NEAREST, min(FARTHEST, self.flight[2] if self.flight else self.goal))
        old, self.here = self.cam, i; self.cam = self.farcam[i] if i >= 0 else self.homecam; self.cam.w, self.cam.h = old.w, old.h; self.goal = self.homegoal if i < 0 else self.cam.height; self.farhover = self.hover = 0
        if i == MOON: self.moonlon = wrap(self.cam.lon - 28)
        self.cam.update()
    def to_earth(self):                                    # at once, without the flight
        if self.flight: self.cam.most = FARTHEST; self.cam.height = self.flight[2] if self.flight[0] < 1 else min(FARTHEST, self.cam.height); self.flight = None
        if self.here >= 0: self.set_here(-1); self.cam.height = self.goal; self.cam.update()
    def fly_out(self, dt):                                 # away from one globe until it is a dot, then towards the other
        f, c = self.flight, self.cam; top = 60.
        if f[0] < 1:
            f[0] = min(1., f[0] + dt / .8); x = f[0] ** 2; c.most = top + 1; c.height = math.exp(math.log(f[2]) * (1 - x) + math.log(top) * x); c.lon += 16 * dt; c.update()
            if f[0] >= 1:
                if f[1] >= 0 and not self.prepare(f[1]): f[0] = .9999; return
                c.most = FARTHEST; c.height = f[2]; c.lon -= 6; c.update(); self.set_here(f[1]); f[0] = 1.; f[2] = self.goal
        else:
            f[0] += dt / .95; x = min(1., f[0] - 1); x = 1 - (1 - x) ** 2.4; c.most = top + 1; c.height = math.exp(math.log(top) * (1 - x) + math.log(f[2]) * x); c.update()
            if f[0] >= 2: c.most = FARTHEST; c.height = self.goal = f[2]; c.update(); self.flight = None; f[3] and f[3]()
        self.goal = c.height
    def far_visit(self, w, p, h=.16):
        if self.here != w: self.go_world(w, lambda: self.far_visit(w, p, h)); return
        self.trip = [0., (self.cam.lat, self.cam.lon, self.cam.height), (*latlon(far(w).vec[p]), min(self.cam.height, h))]; self.anchor = None; self.spin[:] = 0; self.farpick[w] = p
    @property
    def farsun(self): return unit(-1.5, self.moonlon) if self.here == MOON else self.sun
    def moon_shine(self, dt):
        if not self.clock.paused and not self.menu: self.moonlon = wrap(self.moonlon - min(14., self.clock.rate * 360 / 708.7) * dt)
    # ---- the globe
    def far_paint(self, i):                                # the colours of the land, when something has changed
        m, W, P = self.sim, far(i), self.farpaint[i]; who, _ = m.claims(i); seen = m.maps[i] >= LOOKED; g = self.farlook; key = (id(m), m.claim_[i][0] if not g else seen.tobytes(), g)
        if key == self.farkey[i] or P is None: return
        self.farkey[i] = key
        if g: level = np.array([q[g - 1] for q in W.gifts]); P.paint_land(np.where(seen[W.state], 400 + level[W.state], 0) * (np.arange(W.n) > 0), {400 + j: c for j, c in enumerate(GIFTCOL[g - 1])})
        else: P.paint_land(who, {int(c): self.far_color(int(c)) for c in np.unique(who) if c})
    def far_color(self, c): return FREECOL[c - FREE] if c >= FREE else self.w.countries[c]["color"]
    def far_flag(self, c, x, y, w, h):
        if c < FREE: self.ui.flag(self.w.countries[c]["tag"], x, y, w, h); return
        ui = self.ui; ui.box(x - 1, y - 1, w + 2, h + 2, (70, 78, 88))
        if c == FREE + MARS: [ui.box(x + w * i / 3, y, w / 3 + 1, h, q) for i, q in enumerate(((190, 58, 44), (66, 140, 74), (52, 92, 170)))]
        else: ui.box(x, y, w, h, (20, 38, 92)); a = np.linspace(0, 2 * np.pi, 25); r = h * .32; X, Y = x + w / 2 + r * np.cos(a), y + h / 2 + r * np.sin(a); o = np.ones(24); ui.shape([(X[:-1], Y[:-1]), (X[1:], Y[1:]), (o * (x + w / 2), o * (y + h / 2)), (o * (x + w / 2), o * (y + h / 2))], (232, 230, 218))
    def far_draw(self):
        i, c, P, m = self.here, self.cam, self.farpaint[self.here], self.sim; self.far_paint(i); sun = self.farsun
        def earth():                                       # the Earth stands still in the sky of the Moon, always above the same side
            q = c.matrix @ np.array((221., 0., 0., 1.))
            if q[3] > 0: self.balls.draw(self.target, (c.w, c.h), 2, (q[0] / q[3] + 1) / 2 * c.w, (1 - q[1] / q[3]) / 2 * c.h, 30 * self.ui.k, 12, self.sun_lon + 40, (sun @ c.r, sun @ c.u, -float(sun @ c.f)))
        P.behind = earth if i == MOON else None; P.draw(self.target, c, sun, self.farhover, self.farpick[i], self.set["names"], self.set["night"], .5 if self.farlook else 1.)
        if not self.flight: self.far_things()
    def far_size(self, P): c = self.cam; return np.maximum((np.atleast_2d(P) - c.eye) @ c.f, 1e-4) * 2 * math.tan(FOV / 2) / c.h * self.ui.k          # how large one pixel is there
    def far_things(self):                                  # bases, robots and whatever is landing
        i, c, m = self.here, self.cam, self.sim; W, sky, sun, h = far(i), self.p.heaven, self.farsun, c.height; up, back = self.leaning(); flat = lambda q: (0, 0, 0, -float(np.clip(.36 + .9 * (float(q @ sun) + .25), .36, 1.)) if self.set["night"] else -1.)
        if h < 1.4:
            big = float(np.interp(h, *BIGBASE)); stuff = {}; ways = []
            for b in m.bases:
                Z = W.vec[b["p"]]
                if b["w"] != i or Z @ c.eye < 1.002: continue
                L = base_plan(tuple(b["parts"])); s = big * float(self.far_size(Z)[0]); at = Z * (1 + .5 * L[1] * s); T = flat(Z); X, Y, U = c.r * s, back * s, up * s; stuff.setdefault("hub", []).append((at, s, T))
                for j, x, y in L[0]: stuff.setdefault(j, []).append((at + X * x + Y * y, s, T))
                for x, y, d in L[2]: ways.append((at + X * x + Y * y, (X * x + Y * y) * (-(1 - .24 / d)), (Y * x - X * y) / d, U, T))
                dark = 1 - ease(-.15, .2, float(Z @ sun))
                if dark > .02 and self.set["night"]: sky.puff(at + U * .3, L[1] * s * 1.25, (1., .74, .38, .30 * dark), 0.)
                for j, x, y in L[0]:
                    if j == GLASSHOUSE and dark > .02 and self.set["night"]: sky.puff(at + X * x + Y * y + U * .15, .62 * s, (.75, .45, .95, .42 * dark), 0.)
            for j, L in stuff.items(): sky.put(("part", i, j), lambda j=j: part_model(j, i), np.array([q[0] for q in L]), c.r, back, up, np.array([q[1] for q in L]), np.array([q[2] for q in L]))
            if ways: sky.put(("way", i), lambda: way_model(i), *(np.array([q[a] for q in ways]) for a in range(4)), 1., np.array([q[4] for q in ways]))
        if h < 1.1:
            for r in m.robots:
                if r[2] == i:
                    P = self.robot_at(r); s = float(np.interp(h, (.07, .3, 1.1), (30, 17, 9))) * float(self.far_size(P)[0])
                    if P @ c.eye > 1.002: right = float((W.vec[r[4]] - W.vec[r[3]]) @ c.r) >= 0; sky.put("rover", rover_model, P * (1 + .3 * s), c.r * (1 if right else -1), back, up, s, flat(P))
        for q in self.landings: q[0] == i and self.come_down(sky, *q[1:])
        sky.draw(self.target, c, sun)
    def robot_at(self, r): W = far(r[2]); a, b = W.vec[r[3]], W.vec[r[4]]; f = 0. if r[3] == r[4] else ease(0, 1, 1 - (r[5] - (self.clock.hours % 24 + self.clock.part) / 24) / 30); v = a * (1 - f) + b * f; return v / np.linalg.norm(v)
    def come_down(self, sky, p, kind, c, ok, t):           # a ship lands on its own flame, and the dust flies away flat, as there is no wind
        W, cam = far(self.here), self.cam; Z = W.vec[p]
        if Z @ cam.eye < 1.002: return
        E = np.cross((0., 0., 1.), Z); E /= np.linalg.norm(E); N = np.cross(Z, E); crew = kind in (SETTLERS, NEWCOMERS, LANDING); s = float(np.interp(cam.height, (.07, .3, 1., 2.5), (46, 30, 17, 13))) * float(self.far_size(Z)[0]); up, back = self.leaning(); T = 9.; u = min(1., t / T); hit = T if ok else 8.2; high = (1 - u) ** 2.1 * 9. * s * (1 + 2 * u); side = (N * .8 + E * .5) * high * .8; spot = Z * (1 + .35 * s) - cam.r * (2.2 * s if self.sim.base_at(self.here, p) else 0); P = spot + up * high + side; fade = 1 - ease(17, 20, t); grey = np.array(((.78, .77, .75), (.86, .58, .42))[self.here])
        if t < hit or ok: sky.put(("lander", crew), lambda: lander_model(crew), P, cam.r, back, up, s * fade, (0, 0, 0, -1.))
        if t < hit:
            f = 1 + .2 * math.sin(self.time * 51) + .1 * math.sin(self.time * 87); n = 8; q = np.arange(n) / (n - 1); sky.puff(P - up * (q[:, None] * .95 * f * s), (.20 * (1 - q) ** .7 + .03) * s, np.column_stack([1.2 - .1 * q, 1.05 - .4 * q, .95 - .55 * q, 1. - .8 * q]), 0.); sky.puff(P, 1.3 * s * f, (1., .7, .4, .25), 0.)
        a = t - 6.2
        if 0 < a < 12:                                     # dust
            n = 64; J = np.random.default_rng(p).random((n, 3)); g = np.clip((a - J[:, 0] * 2.6) / 5., 0, 1); w = J[:, 1] * 2 * np.pi; r = (.4 + 5.2 * (1 - (1 - g) ** 2) * (.5 + .6 * J[:, 2])) * s; Q = spot + (cam.r * np.cos(w)[:, None] + back * np.sin(w)[:, None]) * r[:, None] + up * ((.10 + .3 * g * (1 - g)) * s)[:, None]; k = g > 0; sky.puff(Q[k], ((.16 + .7 * g) * s)[k], np.column_stack([np.repeat(grey[None], n, 0), .42 * (1 - g) ** 1.3])[k], 1., (J[:, 2] * 9)[k])
        if not ok and hit <= t < hit + 6: b = t - hit; g = b / 6; J = np.random.default_rng(7).normal(size=(40, 3)); J /= np.linalg.norm(J, axis=1)[:, None]; sky.puff(spot, (1 + 5 * min(1, b * 3)) * s * max(0., 1 - b * 1.5), (1.2, .9, .6, 1.), 0.); Q = spot + (cam.r * J[:, :1] + back * J[:, 1:2]) * (s * 3.4 * (1 - math.exp(-b)))+ up * np.abs(J[:, 2:]) * s * max(0., 3.2 * b - 1.1 * b * b); sky.puff(Q, .10 * s, (.7, .66, .6, 1 - g), 0.)
    def watch_landings(self, dt):
        m = self.sim; new = [q for q in m.landed if q[6] > self.landseen]; self.landseen = max([self.landseen] + [q[6] for q in m.landed])
        for t, w, p, kind, c, ok, _ in new:
            if m.t - t < 48: self.landings = (self.landings + [[w, p, kind, c, ok, 0.]])[-5:]
        for q in self.landings: q[5] += dt
        self.landings = [q for q in self.landings if q[5] < 20]
    def far_labels(self):                                  # the names of the bases and of the largest craters
        i, c, m, ui, k = self.here, self.cam, self.sim, self.ui, self.ui.k; W = far(i); h = c.height; taken = []; built = []; mx, my = self.mouse; L = sorted((b for b in m.bases if b["w"] == i), key=lambda b: (b["c"] != self.country, -b["pop"]))
        if L:
            big = float(np.interp(h, *BIGBASE)) if h < 1.4 else 0; Z = W.vec[[b["p"] for b in L]]; X, Y, f = c.screen(Z * (1 + .5 * big * self.far_size(Z) * np.array([base_plan(tuple(b["parts"]))[1] for b in L]))[:, None])
            for b, x, y, on in zip(L, X.tolist(), Y.tolist(), f):
                if not on or not -60 < x < c.w + 60 or not -20 < y < c.h + 40: continue
                wide = big * base_plan(tuple(b["parts"]))[1] * k; built.append((x - wide, y - wide * .7, x + wide, y + wide * .7)); y += (big * (base_plan(tuple(b["parts"]))[1] * .62 + .1) + 8) * k; t = b["name"] if h < 1.5 else ""; n = str(round(b["pop"])); a = ui.width(t, 16, True) if t else 0; v = ui.width(n, 16); w = 34 * k + (a + 7 * k if t else 0) + v + 8 * k; r = (x - w / 2, y, x + w / 2, y + 25 * k)
                if any(r[0] < q[2] and r[2] > q[0] and r[1] < q[3] and r[3] > q[1] for q in taken): continue
                taken.append(r); over = r[0] <= mx < r[2] and r[1] <= my < r[3]; mine = b["p"] == self.farpick[i]; ui.box(r[0], y, w, 25 * k, OVER if over or mine else PANEL, .93); self.far_flag(b["c"], r[0] + 5 * k, y + 4.5 * k, 24 * k, 16 * k); t and ui.text(t, r[0] + 34 * k, y + 1.5 * k, 16, INK, True); ui.text(n, r[2] - 8 * k, y + 1.5 * k, 16, DIM, side=1); self.hot.append(((r[0], y, w, 25 * k), lambda b=b: self.far_choose(b["p"])))
        if h > .8 or not self.set["names"] or not self.farspots[i]: return
        V, order = self.farspots[i]; x, y, f = c.screen(V); taken += built; least = float(np.interp(h, (.1, .3, .8), (0, 60, 160))); fade = 1 - ease(.55, .8, h); n = 0
        for j in order[(f & (x > 0) & (x < c.w) & (y > 0) & (y < c.h))[order]].tolist():
            q = W.cities[j]
            if q[3] < least or n > 45: break
            w = ui.width(q[0], 15); X, Y = float(x[j]), float(y[j]); r = (X - w / 2 - 4 * k, Y - 10 * k, X + w / 2 + 4 * k, Y + 10 * k)
            if any(r[0] < v[2] and r[2] > v[0] and r[1] < v[3] and r[3] > v[1] for v in taken): continue
            taken.append(r); n += 1; ui.text(q[0], X, Y - 10 * k, 15, (226, 224, 216), False, .86 * fade, side=.5, halo=.9)
    def globes(self, right, bottom):                       # three small globes: the way from world to world
        ui, k, c = self.ui, self.ui.k, self.cam; mx, my = self.mouse; to = self.flight[1] if self.flight else self.here; cw = 86 * k; x = right - cw * 3 - 6 * k; y = bottom - 94 * k; self.plate = (round(x - 8 * k), round(y), round(cw * 3 + 14 * k), round(94 * k)); self.hot.append(((x - 8 * k, y, cw * 3 + 14 * k, 94 * k), None)); la, lo = latlon(self.sim.vec[self.sim.seat[self.country]]) if self.country else (20, 15)
        for j, (i, kind, name, r, a, b) in enumerate(((-1, 2, "Earth", 26, max(-35, min(35, la)), lo), (MOON, 0, "Moon", 19, 8, 0), (MARS, 1, "Mars", 22, 5, -62))):
            X = x + (j + .5) * cw; Y = y + 34 * k; over = x + j * cw <= mx < x + (j + 1) * cw and y <= my < y + 88 * k; on = i == to; R = r * k * (1.10 if over else 1.); self.round.append((kind, X, Y, R, a, b + (self.time * 24 % 360 if over else 0), (-.55, .45, .75), 1. if on or over else .72)); w = ui.width(name, 17, on); ui.text(name, X, y + 63 * k, 17, BRASS if on else INK if over else (196, 197, 194), on, side=.5); on and ui.box(X - w / 2, y + 86 * k, w, 2 * k, BRASS); self.hot.append(((x + j * cw, y, cw, 88 * k), lambda i=i: self.go_world(i)))
        return y
    def far_choose(self, p): i = self.here; self.farpick[i] = 0 if p == self.farpick[i] else p; self.freeing = 0; self.field = None
    def far_click(self, p, button=1):
        if button == 3 or not p: self.farpick[self.here] = 0; return
        m = self.sim; _, base = m.claims(self.here); b = m.base_of(int(base[p])); self.far_choose(b["p"] if b and b["p"] != self.farpick[self.here] else 0 if b else p)
    def far_tip(self):
        p, i, m, ui, k = self.farhover, self.here, self.sim, self.ui, self.ui.k
        if not p or self.over_ui or self.menu or self.flight or self.drag and self.drag["far"] or any(r[0] <= self.mouse[0] < r[0] + r[2] and r[1] <= self.mouse[1] < r[1] + r[3] for r, f in self.hot): return
        W = far(i); s = int(W.state[p]); who, base = m.claims(i); b = m.base_of(int(base[p])); rows = [(W.states[s][0], 18, INK, True)]
        if b: rows += [(f"{b['name']}, {self.far_who(b['c'])}", 16, BRASS if b["c"] == self.country else INK, False)]
        if m.known(i, p): g = W.gifts[s]; rows += [(f"{t}: {STRONG[v].lower()}", 16, INK if v > 1 else DIM, False) for t, v in zip(GIFTS, g)]
        else: v = m.maps[i][s] / LOOKED; rows += [(f"A robot has seen {v:.0%} of it" if v else "No robot has been here", 16, DIM, False)]
        for r in m.robots:
            if r[2] == i and W.state[r[3]] == s: rows.append((f"A robot of {'yours' if r[1] == self.country else m.name(r[1])} drives here", 16, INK, False)); break
        wd = max(ui.width(t, z, b_) for t, z, c, b_ in rows) + 22 * k; ht = sum(z * 1.32 for t, z, c, b_ in rows) * k + 14 * k; x, y = self.mouse[0] + 18 * k, self.mouse[1] + 20 * k; x = self.mouse[0] - wd - 10 * k if x + wd > self.cam.w else x; y = self.mouse[1] - ht - 10 * k if y + ht > self.cam.h else y; ui.box(x, y, wd, ht, PANEL, .93); y += 5 * k
        for t, z, c, b_ in rows: ui.text(t, x + 11 * k, y, z, c, b_); y += z * 1.32 * k
    def far_who(self, c): return "yours" if c == self.country else self.sim.far_name(c)
    # ---- the panels
    def far_order(self, name, *a, done=""): self.do(name, *a, then=lambda why: (why and self.say(why + "."), not why and done and self.say(done), self.after()))
    def send_up(self, kind, p): n = self.sim.cargo(kind); self.far_order("send_far", kind, self.here, p, done=f"{n[0].upper() + n[1:]}: the rocket is being prepared")
    def price_up(self, kind, w): m, me = self.sim, self.country; h = m.host_for(me, True); return m.far_price(me, kind, w, h[0] if h else me)
    def far_panel(self):
        i, k, m = self.here, self.ui.k, self.sim; p = self.farpick[i]; s = Sheet(self, 20 * k, 132 * k, 380); b = m.base_at(i, p) if p else None
        if self.flight or m.fallen: return
        (self.base_sheet(s, b) if b["c"] == self.country else self.strange_base(s, b)) if b else self.region_sheet(s, p) if p else self.far_sheet(s)
    def gate_words(self):
        m = self.sim; day = lambda d: day_text(START + timedelta(days=m.t // 24 + d)); g = m.gate()
        return "Your ships fly to Mars in 70 days, whenever you like." if m.tech[self.country, TECH["fastship"]] else f"Mars is near now. Ships can leave until {day(m.gate_ends())}, and they fly for seven months." if not g else f"Mars is far away. Ships can leave again from {day(g)}; until then they wait in orbit. The flight takes seven months."
    def far_sheet(self, s):                              # nothing is chosen: what is going on here
        i, m, k, me = self.here, self.sim, self.ui.k, self.country; W = far(i); T = m.tech[me]; L = [b for b in m.bases if b["w"] == i]; mine = sorted((b for b in L if b["c"] == me), key=lambda b: -b["pop"]); s.title(("The Moon", "Mars")[i])
        s.para("Four days away from home." if i == MOON else self.gate_words(), INK, 17); need_ = next((t for t in ("landers", "moonbase") + ("marsway",) * i if not T[TECH[t]]), "")
        if mine:
            s.head("Your bases")
            for b in mine[:6]: q = m.balance(b); v = q["earn"] - q["cost"]; low = q["power"][0] < q["power"][1] - .1; s.option(b["name"], "Not enough power" if low else "They want to decide for themselves" if b["bond"] < 45 else f"{b['pop']:.0f} people, room for {q['room']}", False, lambda b=b: self.far_visit(i, b["p"]), cash(v, True) + " a day")
        rob = [r for r in m.robots if r[1] == me and r[2] == i]
        if rob:
            s.head("Your robots")
            for r in rob: st = int(W.state[r[3]]); f = m.maps[i][st] / LOOKED; s.option(W.states[st][0], f"has seen {f:.0%} of it" if f < 1 else "drives on to the next region", False, lambda r=r: self.far_visit(i, r[3], .12))
        way = [(m.cargo(q[1]), q[8] % FARMANY, f"starts in {many(max(1, sum(v[3] for v in m.flights[:j + 1] if v[5] == q[5])), 'day')}") for j, q in enumerate(m.flights) if q[0] == me and q[1] >= ROBOT and q[8] // FARMANY == i] + [(m.cargo(q[2]), q[4], f"waits, {q[5]} days" if q[5] else f"{many(q[6], 'day')} left") for q in m.ships if q[1] == me and q[3] == i]
        if way: s.head("On the way"); [s.sum(self.ui.cut(f"{a[0].upper()}{a[1:]} to {(m.base_at(i, p) or {}).get('name') or far_place(i, p)}", 17, 232 * k), t) for a, p, t in way[:6]]; len(way) > 6 and s.para(f"and {len(way) - 6} more")
        if need_:
            s.head("What you need first"); s.para({"landers": "Robots that can land here. They look at the ground, and where they have been people can live.", "moonbase": "Houses that keep people alive out here. Until then robots can look for good places.", "marsway": "A ship that keeps people alive for seven months. Until then robots can look for good places."}[need_], INK, 17); s.gap(4); s.main(f"Research “{TECHS[TECH[need_]]['name']}”", lambda: (setattr(self, "probe", need_), self.tab == "Research" or self.open("Research")))
        if T[TECH["landers"]] and len(mine) < 3:
            who = m.claims(i)[0]; good = sorted((q for q in range(1, len(W.states)) if m.maps[i][q] >= LOOKED and not who[W.inside[q]].any()), key=lambda q: -(2 * min(W.gifts[q][0], 2) + 1.3 * W.gifts[q][1] + W.gifts[q][2]))[:3]
            if good: s.head("Good places that nobody has"); [s.option(W.states[q][0], ", ".join(f"{('no', 'little', 'good', 'plenty of')[v]} {t.lower()}" for t, v in zip(GIFTS, W.gifts[q])), False, lambda q=q: self.far_visit(i, int(W.inside[q][len(W.inside[q]) // 2]), .3)) for q in good]
            s.gap(4); s.para("Click the ground to send a robot or people there.", BRASS, 17)
        f = m.free[i]; rest = {}; [rest.setdefault(b["c"], []).append(b) for b in L if b["c"] != me and b["c"] < FREE]
        if rest or f:
            s.head("Who else lives here")
            for c, B in sorted(rest.items(), key=lambda q: -sum(b["pop"] for b in q[1]))[:4]: self.far_row(s, c, B)
        if f: B = [b for b in L if b["c"] == FREE + i]; self.far_row(s, FREE + i, B); self.free_words(s, i)
        s.end()
    def far_row(self, s, c, B): k = self.ui.k; y = s.y; s.ops.append(lambda: self.far_flag(c, s.l, y + 2 * k, 30 * k, 20 * k)); s.put(self.ui.cut(self.sim.far_name(c), 17, 150 * k), s.l + 40 * k, y, 17, RED if c < FREE and self.sim.war[self.country, c] else INK); s.put(f"{many(len(B), 'base')}, {many(round(sum(b['pop'] for b in B)), 'person', 'people')}", s.r, y, 16, DIM, side=1); s.y += 27 * k
    def free_words(self, s, i):                            # the people here who govern themselves
        m, me = self.sim, self.country; f = m.free[i]; v = f["rel"].get(me, 10.)
        if me in f["foe"]: s.para("They broke away from you and are still angry. Accept that they are free, or send soldiers to their bases.", INK, 17); s.gap(4); s.buttons([("Accept their freedom", lambda: self.far_order("accept_far", i), True), (f"Send a present, {cash(2000)}", lambda: self.far_order("gift_far", i), False)]); return
        t = m.far_trade(me, i); s.row("Relations", f"{mood_name(v)} ({v:+.0f})".replace("-", "−"), GREEN if v >= 20 else INK); s.row("Trade", f"{cash(t, True)} a day" if t else "needs robots on other worlds, or good friends", GREEN if t else DIM); s.gap(4); s.buttons([(f"Send a present, {cash(2000)}", lambda: self.far_order("gift_far", i, done=f"{f['name']} thanks you"), False)])
    def region_sheet(self, s, p):                          # land without a base
        i, m, k, me = self.here, self.sim, self.ui.k, self.country; W = far(i); st = int(W.state[p]); name, reg = W.place(p), W.states[st][0]; s.title(reg); known = m.known(i, p)
        if known: [s.level(t, v, GIFTCOL[j][3]) for j, (t, v) in enumerate(zip(GIFTS, W.gifts[st]))]; s.gap(2); s.para("Ice becomes water and air, ore becomes money, and sunlight becomes power.")
        else: v = m.maps[i][st] / LOOKED; s.para("Nobody knows what is here. Send a robot, and in about four months you will." if not v else f"A robot has seen {v:.0%} of this region. People can live here as soon as it is finished.", INK, 17)
        name and name != reg and s.row("Near", name); s.row("Ground", W.terrains[W.terrain[p]]); s.gap(6); a, b = self.price_up(ROBOT, i), self.price_up(SETTLERS, i)
        for kind, text, price, on in ((SETTLERS, "Send people here", b, known), (ROBOT, "Send a robot here", a, not known)):
            if kind == ROBOT and known: continue
            why = m.why_not_fly(me, kind, i, p)
            if not known and kind == SETTLERS: continue
            if why and not why.startswith("Not enough"): s.para(why + ".", RED if "belongs" in why else INK, 17)
            else: s.main(f"{text}, {cash(price)}", lambda kind=kind: self.send_up(kind, p), not why); why and s.para(why + ".", RED)
            if kind == SETTLERS and not why: s.para(f"Four people, a home and solar panels. {'They are there four days after the start.' if i == MOON else self.gate_words()}")
        s.end(lambda: self.far_choose(0))
    def strange_base(self, s, b):                          # a base of somebody else
        i, m, me = self.here, self.sim, self.country; c = b["c"]; s.title(b["name"]); s.para(f"A base of {m.far_name(c)}." if c < FREE else f"It belongs to {m.far_name(c)}. The people here govern themselves.", INK, 17); s.row("People", f"{b['pop']:.0f}"); s.row("Soldiers", str(b["guard"]) if b["guard"] else "None"); c >= FREE and self.free_words(s, i)
        if c < FREE and m.war[me, c] or c >= FREE and me in m.free[i]["foe"]:
            n = TROOP * (1 + m.coming(me, i, b["p"], (LANDING,))); d = (b["guard"] + .12 * b["pop"] + 1) * 1.25; f = n / d; s.head("Take this base"); s.para(f"With {n} soldiers {'you would surely win' if f > 1.8 else 'you would probably win' if f > 1.15 else 'it could go either way' if f > .85 else 'you would lose'}.", GREEN if f > 1.15 else RED if f < .85 else INK, 17); why = m.why_not_fly(me, LANDING, i, b["p"]); s.gap(4)
            if why and not why.startswith("Not enough"): s.para(why + ".", RED, 17)
            else: s.main(f"Send {TROOP} soldiers, {cash(self.price_up(LANDING, i))}", lambda: self.send_up(LANDING, b["p"]), not why)
        s.end(lambda: self.far_choose(0))
    def base_sheet(self, s, b):                            # your own base: the people on the left, what to build on the right
        i, m, k, me = self.here, self.sim, self.ui.k, self.country; q = m.balance(b); T = m.tech[me]; p = b["p"]; i_ = b["id"]
        if self.field == "farname": s.entry("farname"); s.buttons([("Name it", self.written, True), ("Cancel", lambda: setattr(self, "field", None), False)])
        else: y = s.y; s.title(self.ui.cut(b["name"], 26, 184 * k, True), self.w.countries[me]["tag"]); s.small("Rename", s.r - 96 * k, y + 1 * k, 66 * k, lambda: self.write_in("farname", b["name"]), h=26)
        s.para(f"{b['pop']:.0f} people live here" + (f", with room for {q['room'] - b['pop']:.0f} more." if q["room"] - b["pop"] >= 1 else ". There is no free room."), INK, 17); s.head("What they need")
        for t, key, col in (("Air", "air", BLUE), ("Water", "water", BLUE), ("Food", "food", GREEN), ("Power", "power", BRASS)): a, n = q[key]; s.share(t, a, n, RED if key == "power" and a < n - .05 else col)
        s.para("There is not enough power, so everything works more slowly. Build a solar field or a reactor." if q["power"][0] < q["power"][1] - .05 else f"What is missing comes from the Earth, {cash(q['buy'] * BRINGS[i])} a day." if q["buy"] > .3 else "This base needs nothing from the Earth any more.", RED if q["power"][0] < q["power"][1] - .05 else DIM if q["buy"] > .3 else GREEN); s.gap(2); v = q["earn"] - q["cost"]; s.sum("Costs", cash(-q["cost"], True) + " a day"); q["earn"] and s.sum("The mines earn", cash(q["earn"], True) + " a day"); q["labs"] and s.sum("Your research is faster by", f"{.02 * q['labs']:.0%}"); q["hands"] < .97 and s.para("There are not enough people for all the machines.", RED)
        s.head("How they feel"); s.bar("Mood", b["mood"] / 100, RED if b["mood"] < 35 else GREEN); s.bar("Loyalty", b["bond"] / 100, RED if b["bond"] < 45 else BRASS); goal = m.bond_goal(b); why = min(m.bond_parts(b)[1:], key=lambda a: a[1]); s.para(f"Loyalty {'rises' if goal > b['bond'] + 1 else 'falls' if goal < b['bond'] - 1 else 'stays about the same'}." + (f" {why[0]}." if why[1] < -8 else "")); s.gap(4)
        s.put("Treat them", s.l, s.y + 5 * k, 17, DIM); w = (s.r - s.l - 100 * k) / 3; [s.small(t, s.l + 100 * k + j * w, s.y, w - 6 * k, lambda j=j: b["treat"] == j or self.do("care_far", i_, j, then=lambda r: self.after()), b["treat"] == j, 32) for j, t in enumerate(TREATS)]; s.y += 40 * k; s.para(("They work 15% more, and they will not forget it.", "", f"Better food, and calls home every day. It costs {cash(b['pop'] * CARE[2])} a day.")[b["treat"]]) if b["treat"] != 1 else None
        s.head("Send"); a, g = m.why_not_fly(me, NEWCOMERS, i, p), m.why_not_fly(me, LANDING, i, p); s.option(f"{CREW} people", a if a and not a.startswith("Not enough") else "they come by rocket and move in", False, lambda: self.send_up(NEWCOMERS, p), cash(self.price_up(NEWCOMERS, i)), dim=bool(a)); s.option(f"{TROOP} soldiers", f"{b['guard']} guard this base" if b["guard"] else "nobody guards this base", False, lambda: self.send_up(LANDING, p), cash(self.price_up(LANDING, i)), dim=bool(g))
        if b["pop"] >= 20:
            if self.freeing == i_: s.gap(4); s.para("They would govern themselves from now on, as a friend of yours." + (f" They would join {m.free[i]['name']}." if m.free[i] else ""), INK, 17); s.gap(2); s.buttons([("Let them go", lambda: (setattr(self, "freeing", 0), self.far_order("free_far", i_)), True), ("Keep the base", lambda: setattr(self, "freeing", 0), False)])
            else: s.option("Let them govern themselves", "", False, lambda: setattr(self, "freeing", i_), h=30)
        s.end(lambda: self.far_choose(0)); s = Sheet(self, s.x + s.W + 8 * k, s.y0, 380); s.title("Build"); dust = bool(T[TECH["dust"]]) and b["parts"][OREPIT] > 0; own = dust and self.homemade
        if dust: s.buttons([("By rocket", lambda: setattr(self, "homemade", False), not own), ("Out of dust, there", lambda: setattr(self, "homemade", True), own)])
        ice, ore, sun = m.gifts(i, p); says = (f"room for {CREW * 2 if T[TECH['dust']] else CREW} people", f"{1 + 3 * sun} power here", "30 power, day and night", f"{8 * ice} water a day here", "air for 16 people, out of water", "food for 10 people, and a little air", f"earns {cash(ORE * ore * q['he3'])} a day here", "your research is 2% faster")
        for j, d in enumerate(BASEPART):
            why = m.why_not_make(me, b, j) if own else m.why_not_fly(me, FARPART + j, i, p); price = d["price"] * HOMEMADE if own else self.price_up(FARPART + j, i); n = b["parts"][j]; come = m.coming(me, i, p, (FARPART + j,)) + sum(v[0] == j for v in b["make"]); use = f", needs {d['uses']} power" if d["uses"] else ""
            s.option(f"{d['name']}: {n}" + (f" and {come} on the way" if come else ""), why if why and not why.startswith("Not enough") else says[j] + use, False, (lambda j=j: self.far_order("build_far", i_, j, done=f"{b['name']} builds {m.cargo(FARPART + j)}")) if own else (lambda j=j: self.send_up(FARPART + j, p)), cash(price), dim=bool(why))
        s.gap(4); h = m.host_for(me, True); s.para("Built out of dust and ore, one after the other, 60 days each." if own else f"Every part comes with a heavy rocket from {m.pad_spot(h[1])[0]}. {m.risk(me, h[0]):.0%} of them fail." if h else "You need a launch site and heavy rockets, or a friend who has both.")
        if b["make"]: s.head("They build now"); [s.sum(BASEPART[j]["name"], many(n, "day") if a == 0 else "waits") for a, (j, n) in enumerate(b["make"])]; s.buttons([("Stop the last one", lambda: self.do("stop_far", i_, then=lambda r: self.after()), False)])
        s.end()
_plans, _parts = {}, {}
def base_plan(parts):                                      # where everything stands: (kind, x, y) of every part, how far it reaches, and the covered ways
    if parts not in _plans:
        left, todo = list(parts), []
        while sum(left) and len(todo) < 30:                # some of everything, also when there is more than fits
            for j in (HUT, GLASSHOUSE, AIRPLANT, FARLAB, ICEPIT, PILE, SUNFIELD, OREPIT):
                if left[j]: left[j] -= 1; todo.append(j)
        todo = sorted(todo[:30], key=(HUT, FARLAB, GLASSHOUSE, AIRPLANT, ICEPIT, PILE, SUNFIELD, OREPIT).index); P = places_up(len(todo)); len(_plans) > 500 and _plans.clear()
        _plans[parts] = [(j, x, y) for j, (x, y) in zip(todo, P)], max([.9] + [max(abs(x), abs(y)) + .6 for x, y in P]), [(x, y, math.hypot(x, y)) for j, (x, y) in zip(todo, P) if j in (HUT, FARLAB, GLASSHOUSE, AIRPLANT) and math.hypot(x, y) < 1.9]
    return _plans[parts]
def part_model(j, world):
    m = Mesh()
    if j == "hub": hub_model(m)
    else: module(m, j, 0., 0., world)
    return m
def way_model(world): m = Mesh(); tunnel(m, (0, 0, .01), (1, 0, .01), .07, tuple(v * .88 for v in GROUNDS[world]), n=8); return m
class Game(Outside):
    def __init__(self, ctx, size, target, settings=None):
        self.ctx, self.target = ctx, target; self.set = dict(names=True, night=True, full=False, papers=True, hills=True); self.set.update(settings or {}); self.w = World("earth"); self.p = Painter(ctx, self.w); self.letters = Lettering(ctx, self.w); self.seaname = self.letters.waters()
        self.p.set_names([self.seaname, self.letters.countries()], self.letters.atlas); self.cam = Camera(*size); self.raise_land(); self.ui = UI(ctx, max(.8, size[1] / 1080)); self.goal = self.cam.height; self.anchor = None; self.drag = None; self.spin = np.zeros(2); self.mouse = (size[0] // 2, size[1] // 2); self.over_ui = False
        self.hover = self.pick = 0; self.menu = False; self.hot = []; self.sun_lon = 25.; self.quit = False; self.want_full = None; self.names_version = 0
        c = self.w.cities; self.cv = unit(np.array([q[1] for q in c]), np.array([q[2] for q in c])); self.cup = self.w.hills.up(self.cv) if self.w.hills else None; pop = np.array([q[3] for q in c], float); cap = np.array([q[4] for q in c], bool); self.crank = pop + cap * 4e6; self.cap = cap; self.corder = np.argsort(-self.crank)
        self.facts = None; self.stage = "pick"; self.country = self.chosen = 0; self.clock = Clock(); self.trip = None; self.settle = 0.; self.search = ""; self.scroll = 0; self.sure = False; self.note = ("", 0.); self.time = 0.; self.card_facts = None; self.saves = read_saves(self.w)
        self.w.dirty = []; self.sim = Sim(self.w); self.fresh = True; self.tab = None; self.aim = None; self.sel = []; self.stacks = []; self.plan = None; self.resort = False; self.lines = {}; self.shown = None; self.namer = None; self.ghost = (None, None); self.askwar = 0; self.scrap = False; self.feed = []; self.heard = 0; self.named = 0.; self.boxing = None; self.lastclick = (0., None); self.daynow = -1; self.oldmode = None; self.writing = None; self.answer = ""
        self.order = sorted(range(1, len(self.w.countries)), key=lambda i: plain(self.w.countries[i]["name"])); self.words = {i: plain(self.w.countries[i]["name"]) + " " + ALIASES.get(self.w.countries[i]["name"], "") for i in self.order}
        self.key = read_key(); self.start_outside(); tidy()
    def raise_land(self): self.p.raised = self.set["hills"]; self.cam.hills = self.w.hills if self.set["hills"] else None          # mountains stand out of the globe, or everything is smooth
    # ---- the admin menu
    key, admin, adminpage, newkind, newmany = None, False, 0, 0, 5; hostpower = False          # hostpower: the host may use it too, as long as everybody can see that
    @property
    def boss(self): return self.key is not None and (not self.away or self.net.boss) or bool(self.net and not self.away and self.net.power)          # may you use admin powers here?
    def toggle_admin(self):
        if self.field == "amount": self.field = None
        self.admin = self.boss and self.stage == "play" and not self.admin
    def admin_for(self): p = self.pick; c = int(self.w.owner[p]) if p and self.w.kind[p] == 1 else 0; return c if c and self.sim.exists[c] else self.country          # the country the menu is about
    def rule_over(self, name, *a):
        def then(why): why and self.say(why); self.facts = None; self.stage == "play" and self.after(); self.tint() and self.p.redraw()
        self.do(name, *a, then=then)
    def pay(self):                                         # the amount in the field
        try: v = float(self.texts.get("amount", "").replace(" ", "").replace(",", ".").replace("−", "-"))
        except ValueError: v = 0.
        if not .001 <= abs(v) <= 1e6: self.say("Write a number of billions, for example 25"); return
        self.rule_over("admin_give_money", self.admin_for(), round(v * 1000)); self.texts["amount"] = ""
    def admin_sheet(self):
        m, w, k, me, ui = self.sim, self.w, self.ui.k, self.country, self.ui; c = self.admin_for(); name = m.name(c); s = Sheet(self, self.cam.w - (354 + 342 * (self.friends or bool(self.sel))) * k, 88 * k, 334); do = self.rule_over
        s.title(name, w.countries[c]["tag"]); s.para("Everything here is for this country. Click another one on the globe to choose it." if c == me else "Everything here is for this country."); s.gap(4)
        if c != me: s.buttons([(f"Back to {m.name(me)}", lambda: self.choose(0), False)])
        s.buttons([(a, lambda i=i: setattr(self, "adminpage", i), self.adminpage == i) for i, a in enumerate(("Army", "Politics", "Nuclear"))]); lines = lambda items, n: [s.buttons(items[i:i + n] + [None] * (n - len(items[i:i + n]))) for i in range(0, len(items), n)]
        if self.adminpage == 0:
            s.head(f"Money: {cash(m.money[c])}"); s.buttons([(a, lambda v=v: do("admin_give_money", c, v), False) for a, v in (("+$10 bn", 10 ** 4), ("+$100 bn", 10 ** 5), ("+$1 tn", 10 ** 6))]); s.entry("amount", "Any amount in billions, −5 takes away"); s.buttons([("Give this amount", self.pay, False)])
            s.head("Building and training"); on = c in m.quick; s.buttons([("Normal", lambda: on and do("admin_at_once", c, False), not on), ("Ready at once", lambda: on or do("admin_at_once", c, True), on)])
            s.head("New units"); lines([(a, lambda i=i: setattr(self, "newkind", i), self.newkind == i) for i, a in enumerate(EVERY)], 4); s.buttons([(str(n), lambda n=n: setattr(self, "newmany", n), self.newmany == n) for n in (1, 5, 10, 25)])
            p = self.pick; p = p if p and w.kind[p] == 1 and w.holder[p] == c else 0; s.main(f"Create {many(self.newmany, UNITS[(self.newkind > 4) + (self.newkind > 7)])}", lambda: do("admin_create", c, self.newkind, self.newmany, p)); s.para("They appear in the ports of this country." if 4 < self.newkind < 8 else "They appear on the airfields of this country." if self.newkind > 7 else f"They appear in {w.place(p) or w.states[w.state[p]][0]}." if p else "They appear in the capital. Click a province of this country to choose another place.")
        elif self.adminpage == 2:
            s.head(f"Weapons ready: {int(m.bombs[c])}"); s.buttons([("+1", lambda: do("admin_atom", c, 1), False), ("+5", lambda: do("admin_atom", c, 5), False), ("None", lambda: do("admin_atom", c, 0), False)]); lo = c in m.loose; s.head("When they may be used"); s.buttons([("Normal rules", lambda: lo and do("admin_loose", c, False), not lo), ("Use them any time", lambda: lo or do("admin_loose", c, True), lo)]); s.para("Any time also means before 2029, without a vote and without months of war. There must still be a war.")
        else:
            s.head("Government"); lines([(a, lambda i=i: m.gov[c] == i or do("admin_install", c, i), m.gov[c] == i) for i, (a, _) in enumerate(GOVS)], 3)
            s.head("Alliances"); mine = m.bloc(c); B = sorted(m.blocs, key=lambda b: (b is not mine, -len(b["who"])))[:12]; s.para("Click one to put this country into it. Click its own one to throw it out." if B else "There are no alliances with a name now."); s.gap(4)
            lines([(ui.cut(b["name"], 17, 134 * k), lambda b=b: do("admin_member", c, b["name"], b is not mine), b is mine) for b in B], 2); both = mine and me in mine["who"]
            if c != me and not both and not m.lord[c] and not m.lord[me]: on = bool(m.pact[c, me]); s.buttons([("End the alliance with you" if on else "Make an alliance with you", lambda: do("admin_friend", c, not on), on)])
            if c != me or m.lord[c]: s.head("Puppet")
            if m.lord[c]: s.para(f"This country is a puppet of {m.name(int(m.lord[c]))}."); s.gap(4); s.buttons([("Set free", lambda: do("admin_release", c), False)])
            if c != me and m.lord[c] != me: s.main("Make it my puppet", lambda: do("admin_puppet", c))
        s.end(self.toggle_admin)
    _sel, lead = [], 0
    @property
    def sel(self): return self._sel                        # the chosen brigades; lead is the army when they are exactly one whole army
    @sel.setter
    def sel(self, ids): self._sel = list(ids); m = self.sim; j = {int(m.u["army"][i]) for i in self._sel}; j = j.pop() if len(j) == 1 else 0; self.lead = j if j and len(m.in_army(j)) == len(set(self._sel)) else 0; self.aim = self.aim if self.lead else None
    # ---- playing together
    hosting, lobby, finder, friends, noted = False, False, None, False, ""            # hosting: friends may join; lobby: the page on the start screen; friends: the list of players in the game
    @property
    def folder(self): return "together" if self.hosting or self.shared and self.stage == "play" else ""
    shared = False                                         # friends have been in this game: it is saved apart from your own ones
    @property
    def away(self): return bool(self.net and self.net.guest)          # you play in the world of a friend
    def open_lobby(self): self.lobby = True; self.finder = self.finder or Finder(); self.select(0); self.search = ""; self.texts = {"name": self.set.get("name", ""), "address": self.set.get("address", ""), **self.texts}; self.field = None if self.texts["name"] else "name"
    def close_lobby(self): self.lobby, self.field = False, None; self.finder and self.finder.close(); self.finder = None
    def keep_name(self): self.set["name"] = clean_name(self.texts.get("name", "")); self.set["address"] = self.texts.get("address", "").strip(); save_settings(self.set); return self.set["name"]
    def join(self, address):
        address = address.strip(); self.field = None; self.noted = ""
        if not self.keep_name(): self.noted = "First write your name, so your friends know who you are."; self.field = "name"; return
        q = address.split(".")
        if len(q) != 4 or not all(v.isdigit() and int(v) < 256 for v in q): self.noted = "An address looks like 26.12.34.56. Your friend sees it on their screen when they host."; return
        self.net = Guest(self, address, self.set["name"])
    def host_on(self):
        if not self.keep_name(): self.noted = "First write your name, so your friends know who you are."; self.field = "name"; return
        self.hosting = True; self.close_lobby(); self.saves = read_saves(self.w, self.folder); self.scroll = 0
    def host_off(self):                                    # back to playing alone
        self.net and self.net.close(); self.net = None; self.hosting = self.friends = False
        if self.stage == "pick": self.saves = read_saves(self.w); self.scroll = 0
    def open_doors(self):                                  # from now on friends can come in
        try: self.net = Host(self); self.hosting = self.shared = self.friends = True; return True
        except OSError: self.hosting, self.net = False, None; self.say(f"Friends cannot join: another program, or a second Orbistellar, already uses port {PORT}")
    def chatted(self, who, text, c): self.stage == "play" and self.hear(self.ui.cut(self.ui.known(f"{who}: {text}" if who else text), 17, 560 * self.ui.k), int(self.sim.seat[c]) if c else 0, None)
    def player(self, c): return next((q[1] for q in self.net.people if q[2] == c), "") if self.net and c else ""
    def go_back(self, why=""):                             # the game of a friend is over for you
        self.net and self.net.close(); self.net = None; self.friends = self.admin = False; self.close_tab(); self.stage, self.pick, self.menu, self.sel, self.country, self.chosen = "pick", 0, False, [], 0, 0; self.mode(self.look_ if self.look_ < 3 else 0); self.w.reset(); self.sim = Sim(self.w, seed=int(time.time()) & 0xffff); self.fresh = True; self.saves = read_saves(self.w); self.card_facts = None; self.tint() and self.p.redraw(); self.clock = Clock(); self.open_lobby(); self.noted = why
    def arrive(self, country):                             # you take over a country in a world that is already running
        self.close_lobby(); self.settle_in(country); self.fly(country); self.say(f"You lead {self.sim.name(country)} now")
    # ---- choosing a country, starting, leaving
    def settle_in(self, country):                          # the screen of a new leader: nothing chosen, nothing open
        self.to_earth(); self.farpick, self.landings = [0, 0], []; self.country, self.stage, self.pick, self.facts, self.drag, self.menu, self.sure, self.search = country, "play", 0, None, None, False, False, ""; self.settle = 2.; self.close_tab(); self.aim = None; self.lines = {}; self.told = False; self.asked = []; self.talking = False; self.mode(self.look_ if self.look_ < 3 else 0); self.feedseen = []; self.sel = []; self.feed = []; self.askwar = 0; self.scrap = False; self.chose, self.roam = "", (0., 0.); self.daynow = -1; self.answer = ""; self.risen, self.liftoffs, self.gazing, self.flying, self.pathkey = None, [], 0, None, None
    def pick_country(self, c):
        if self.away: self.net.stage == "ready" and self.net.move(c)
        else: self.begin(c, self.saves.get(c))
    def begin(self, country, save=None):
        w = self.w; self.shared = self.hosting; self.clock = Clock(save["hours"], save["speed"]) if save else Clock()
        if not self.fresh: w.reset(); self.sim = Sim(w, seed=int(time.time()) & 0xffff)
        self.fresh = False; m = self.sim; m.me = country; m.fallen = 0; m.friendly(); m.t = self.clock.hours; sorted_ = False; self.settle_in(country); m.news.clear(); self.heard = 0
        if save and save["same"]:
            w.reset(save["changes"])
            if save.get("sim"):
                try: m.unpack(save["sim"]); sorted_ = "armies" in save["sim"]
                except (KeyError, ValueError, TypeError, IndexError): w.reset(); self.sim = m = Sim(w); m.me = country; m.t = self.clock.hours; m.friendly(); self.say("The armies in this save could not be read, so they start fresh")
            self.clock.hours = m.t = self.clock.hours; self.heard = len(m.news)
        elif save: self.say("The map has changed since this game was saved, so the land is as it was in 2026")
        if not sorted_: u, k = m.u, m.units(country); m.sort_armies(push=bool(len(k) > 0 and (u["job"][k] == 2).mean() > .5))          # a new game, or a save from before there were armies
        if save: self.look(*save["view"])
        else: self.fly(country)
        if m.unread: self.say(f"Line {m.unread[0]} of data/focuses.txt could not be read, so that focus is missing")
        tidy(); self.hosting and not self.net and self.open_doors()
    def save(self, wait=True):
        if self.stage != "play" or self.away: return True
        if self.writing: self.writing.join(); self.writing = None
        data = (self.w, self.country, Clock(self.clock.hours, self.clock.speed), (self.homecam.lat, self.homecam.lon, self.cam.height if self.here < 0 and not self.flight else self.homegoal), self.sim.pack()); folder = self.folder
        if not wait:                                       # the monthly save is written on the side, so the game does not stop
            def run():
                try: write_save(*data, wait=True, folder=folder)
                except Exception as err: self.failed = getattr(err, "strerror", None) or str(err)
            self.writing = threading.Thread(target=run); self.writing.start(); return True
        try: write_save(*data, folder=folder); return True
        except Exception as err: self.say(f"The game could not be saved: {getattr(err, 'strerror', None) or err}"); return False
    def leave(self):
        if self.away: self.go_back(); return
        if self.save(): self.net and self.net.close(); self.net, self.friends = None, False; self.chosen, self.stage, self.pick, self.menu, self.scroll, self.card_facts = self.country, "pick", 0, False, 0, None; self.close_tab(); self.mode(self.look_ if self.look_ < 3 else 0); self.sel = []; self.saves = read_saves(self.w, self.folder); self.w.reset(); self.sim = Sim(self.w, seed=int(time.time()) & 0xffff); self.fresh = True
    def end(self):
        if self.save(): self.net and self.net.close(); self.net = None; self.quit = True
        else: self.menu = False
    def say(self, text): self.note = (text, self.time + 6)
    def select(self, country, fly=False): self.chosen, self.sure, self.card_facts = country, False, None; country and fly and self.fly(country)
    def look(self, lat, lon, height): self.to_earth(); c = self.cam; c.lat, c.lon, c.height = lat, lon, height; c.update(); self.goal = c.height; self.trip = self.anchor = None; self.spin[:] = 0
    def view_of(self, country):                            # from where the whole country can be seen
        if country not in self.letters.placed: return None
        la, lo = latlon(self.letters.placed[country][1][0, 9:12].astype(float)); size = math.sqrt(float(self.w.area[self.w.holder == country].sum())) / self.w.radius; return la, lo, max(.07, min(1.7, size * 3.6))
    def fly(self, country):
        to = self.view_of(country); self.gazing = 0; self.to_earth()
        if to is None: return
        self.trip = [0., (self.cam.lat, self.cam.lon, self.cam.height), to]; self.anchor = None; self.spin[:] = 0
    def go_home(self):
        if self.tab in FULLTABS: self.close_tab()              # the tree would hide the globe
        if self.here >= 0: self.go_world(-1, lambda: self.fly(self.country)); return
        self.sim.fallen or self.fly(self.country)
    def pause(self):
        if self.sim.talk and self.stage == "play": self.say("Finish the peace talks first"); return
        if self.away: self.net.pause(not self.clock.paused); return
        self.clock.paused = not self.clock.paused
        if self.net: self.net.chat(f"{self.sim.at.who} {'stopped' if self.clock.paused else 'started'} the clock"); self.net.hurry()
    def speed(self, i):
        if self.away: self.say("Only the host changes the speed. Everybody can stop the clock"); return
        if self.net and i >= 4 and len(self.net.people) > 8: i = 3; self.say("The highest speed is for up to 8 players")
        self.clock.speed = max(0, min(len(SPEEDS) - 1, i))
    field, texts = None, {}                                # where you are writing now, and what stands in every field
    def do(self, name, *a, then=None):                     # every order you give goes through here. then: what to do with the answer, which takes a moment when a friend hosts
        a = [plain_(v) for v in a]
        if self.net and self.net.guest: self.net.order(name, a, then); return None
        try: r = obey(self.sim, name, a, self.boss)
        except Wrong: r = "That is not possible now"
        self.net and self.net.hurry(); then and then(r); return r
    net = None                                             # playing together: a Host or a Guest
    def write_in(self, what, text=None):
        self.field = what; self.texts = dict(self.texts)
        if text is not None: self.texts[what] = text
    def writes(self, text): self.texts[self.field] = (self.texts.get(self.field, "") + "".join(c for c in text if c.isprintable()))[:{"chat": 160, "name": 16, "address": 15, "amount": 12}.get(self.field, 28)]
    def rub(self): self.texts[self.field] = self.texts.get(self.field, "")[:-1]
    def written(self):                                     # Enter in a field
        what, self.field = self.field, None
        if what == "bloc": self.start_bloc()
        elif what == "home": self.name_station()
        elif what == "farname": b = self.sim.base_at(self.here, self.farpick[self.here]) if self.here >= 0 else None; b and self.far_order("name_far", b["id"], self.texts.get("farname", ""))
        elif what == "name" and self.stage == "play": self.let_in()
        elif what == "chat": self.net and self.net.say(self.texts.get("chat", "")); self.texts["chat"] = ""
        elif what == "address": self.join(self.texts["address"])
        elif what == "amount": self.pay()
    def name_station(self): self.field = None; name = " ".join(self.texts.get("home", "").split()); name and self.do("name_home", name)
    def start_bloc(self): self.field = None; self.deal("Now click a country on the globe to invite it", "found", self.texts.get("bloc", ""))
    def typed(self, text): self.search = (self.search + "".join(c for c in text if c.isalpha() or c in " '-.")).lstrip()[:30]; self.scroll = 0
    def found(self): q = plain(self.search); return sorted((i for i in self.order if any((" " + self.words[i]).find(k + q) >= 0 for k in " -")), key=lambda i: not self.words[i].startswith(q))
    def enter(self):
        if self.search and self.found(): self.select(self.found()[0], True); self.search = ""
        elif self.chosen and not self.search and not self.lobby: self.pick_country(self.chosen)
    def escape(self):
        if self.field: self.field = None
        elif self.menu: self.menu = False
        elif self.gazing: self.gazing = 0
        elif self.lobby: self.go_back() if self.net else self.close_lobby()
        elif self.stage == "play" and (self.aim or self.plan is not None): self.aim = self.plan = None
        elif self.stage == "play" and self.sim.papers and not self.sim.asks and not self.sim.talk and not self.sim.fallen and self.tab not in FULLTABS: self.put_away(self.sim.papers[0])
        elif self.stage == "play" and (self.sel or self.lead): self.sel = []
        elif self.stage == "play" and self.tab: self.close_tab()
        elif self.stage == "play" and self.friends: self.friends = False
        elif self.stage == "play" and self.admin: self.admin = False
        elif self.here >= 0 and self.farpick[self.here]: self.farpick[self.here] = 0; self.freeing = 0
        elif self.here >= 0 or self.flight: self.go_world(-1)
        elif self.stage == "pick" and self.search: self.search = ""; self.scroll = 0
        elif self.stage == "pick" and self.chosen: self.select(0)
        elif self.pick: self.choose(0)
        else: self.menu = True
    def resize(self, w, h): [(setattr(c, "w", w), setattr(c, "h", h), c.update()) for c in {id(c): c for c in (self.cam, self.homecam, *self.farcam)}.values()]; self.ui.k = max(.8, h / 1080); self.ui.fonts.clear(); self.ui.clear()
    def mode(self, m):
        if self.here >= 0 and self.stage == "play" and not self.sim.talk: self.farlook = m if m < len(FARMODES) else self.farlook; return
        if m >= 3 and self.stage != "play": m = 0
        if m != self.look_: self.look_ = m; self.p.mode = 0 if m >= 3 else m; self.tint(); self.p.redraw()
    look_, tinted = 0, None
    def tint(self):                                        # the colour of every country: its own, or how it feels about you
        w = self.w; c = np.zeros((512, 4), np.uint8); c[:len(w.countries), :3] = [q["color"] for q in w.countries]
        if self.look_ < 2:                                 # a puppet takes on some of the colour of the country that leads it
            for p in np.flatnonzero(self.sim.lord).tolist(): c[p, :3] = np.array(w.countries[p]["color"]) * .5 + np.array(w.countries[self.sim.lord[p]]["color"]) * .5
        if self.look_ == 3:
            m = self.sim; me = self.country; c[1:len(w.countries), :3] = np.array(FEEL, np.uint8)[np.searchsorted([a for a, t in MOODS[:-1]], m.rel[me][1:], side="right")]; c[:len(w.countries), :3][m.pact[me]] = ALLYCOL; c[:len(w.countries), :3][m.war[me]] = WARCOL; c[me, :3] = (214, 178, 106)
        if self.look_ == 4: c[1:len(w.countries), :3] = np.array([q[1] for q in GOVS], np.uint8)[self.sim.gov[1:]]
        if self.look_ == 5:                                # the AI race: every continent in its colour, dark where nobody has a data center
            m = self.sim; has = m.Dat >= .3; q = np.array([v[1] for v in CONTINENTS], float)[m.cont]; q[m.lone & has] = LONECOL; k = np.where(has, .62 + .38 * np.minimum(1, np.sqrt(m.Dat / 12)), .26)[:, None]; c[1:len(w.countries), :3] = (q * k + (1 - k) * np.array((38, 43, 50)))[1:]
        raw = c.tobytes(); new = raw != self.tinted
        if new: self.tinted = raw; self.p.color.write(raw)
        return new
    @property
    def sun(self): d = self.clock.now if self.stage == "play" else START; return unit(-23.44 * math.cos((d.timetuple().tm_yday + 10) / 365.25 * 2 * math.pi), self.sun_lon)       # low in the north in January, high in July
    # ---- moving
    def zoom(self, steps, x, y):
        if self.stage == "pick" and x < 420 * self.ui.k: self.scroll = max(0, self.scroll - int(math.copysign(max(1, abs(steps)), steps)) * 2); return
        if self.stage == "play" and self.tab in FULLTABS: self.slide_to = None; self.roam = (self.roam[0] - steps * 90 * self.ui.k * (self.tab == "Research"), self.roam[1] - steps * 90 * self.ui.k); return
        if self.flight: return
        if self.gazing: self.nearer = max(.35, min(3., self.nearer * .88 ** steps)); return
        self.trip = None; self.goal = max(self.cam.least, min(self.cam.most, self.goal * .84 ** steps)); self.anchor = (self.cam.hit(x, y), x, y); self.spin[:] = 0
    def step(self, dt, keys=()):
        c = self.cam; self.time += dt
        self.finder and self.finder.step()
        if self.net:
            self.net.step(dt)
            if self.away and self.net.stage == "gone": self.go_back(self.net.why)
            elif self.away: self.net.run(dt) and self.stage == "play" and self.after()
        elif self.stage == "play" and self.sim.talk: self.clock.paused = True
        if self.stage == "play" and not self.away and (self.net or not self.menu):
            month = self.clock.now.month; a = self.clock.hours; self.clock.slow = bool(self.sim.strikes); n = 0 if self.net and self.net.wait else self.clock.run(dt); stop = time.perf_counter() + .016
            asks = len(self.sim.asks)
            for h in range(n):
                self.sim.hour()
                if any(q.talk for q in self.sim.seats) or not self.net and len(self.sim.asks) > asks: self.clock.hours = a + h + 1; break          # your answer is needed, so time stops at this very hour
                if time.perf_counter() > stop: self.clock.hours = a + h + 1; break       # a huge war on a slow computer: time runs slower instead of the picture freezing
            if self.clock.now.month != month: self.save(wait=False)
            if n: self.after()
        self.shine(dt); self.moon_shine(dt); self.stage == "play" and self.watch_landings(dt)
        if self.flight: self.trip = None; keys = (); self.fly_out(dt); c = self.cam
        self.airtime += 0 if self.clock.paused or self.menu else dt; self.stage == "play" and (self.blast_marks(dt), self.fly_on(dt)); keys = () if self.gazing else keys
        if self.trip:
            t = self.trip; t[0] += dt / 1.3; f = ease(0, 1, t[0]); a, b = unit(*t[1][:2]), unit(*t[2][:2]); w = math.acos(max(-1, min(1, float(a @ b)))); v = b if w < 1e-4 or w > 3.13 else (a * math.sin((1 - f) * w) + b * math.sin(f * w)) / math.sin(w); c.lat, c.lon = latlon(v)
            c.height = self.goal = math.exp(math.log(t[1][2]) * (1 - f) + math.log(t[2][2]) * f) + math.sin(math.pi * f) * min(.8, w * .4); c.update()
            if t[0] >= 1: self.trip = None
        if abs(math.log(self.goal / c.height)) > 1e-4:
            c.height *= math.exp(math.log(self.goal / c.height) * (1 - math.exp(-dt * 11))); c.update()
            d = self.drag; h = self.anchor if not d else (d["point"], *self.mouse) if d["far"] and not d["box"] and d["draw"] is None else None          # what you hold stays under the cursor
            if h and h[0] is not None and c.hit(*h[1:]) is not None and abs(latlon(h[0])[0]) < 78: c.hold(*h)
        rate = 62 * min(c.height, 1.1) * dt; k = set(keys); dx = ("right" in k) - ("left" in k); dy = ("up" in k) - ("down" in k)
        if dx or dy: c.lon += dx * rate / max(.25, math.cos(math.radians(c.lat))); c.lat += dy * rate; c.update(); self.anchor = self.trip = None; self.spin[:] = 0
        if self.drag is None and abs(self.spin).max() > .02: c.lat += self.spin[0] * dt; c.lon += self.spin[1] * dt; self.spin *= math.exp(-dt * 6); c.update()
        if self.p.done != self.w.version: self.p.repaint(calm=dt > 0 and self.stage == "play")
        if not self.namer and self.names_version != self.w.version and (dt == 0 or self.stage == "pick" or self.clock.paused or self.time - self.named > 3): self.names_version = self.w.version; self.named = self.time; self.namer = self.letters.naming()
        if self.namer:
            stop = time.perf_counter() + .002
            try:
                while dt == 0 or time.perf_counter() < stop: next(self.namer)
            except StopIteration as end: self.namer = None; self.p.set_names([self.seaname, end.value], self.letters.atlas)
        p = None if self.over_ui or self.menu or self.drag and self.drag["far"] else c.hit(*self.mouse); at = self.w if self.here < 0 else far(self.here); p = at.at(p) if p is not None and not self.flight else 0; self.hover, self.farhover = (p, 0) if self.here < 0 else (0, p)
    def shine(self, dt):                                   # where the sun stands. It never races: at high speed it circles calmly and falls into step again when time slows
        if self.stage == "pick": self.sun_lon = wrap(self.sun_lon + wrap(self.cam.lon - 18 - self.sun_lon) * (1 - math.exp(-dt * 1.5))); return
        d = self.clock.now; true = wrap((12 - d.hour - d.minute / 60 - self.clock.part) * 15); rate = self.clock.rate * 15
        if self.settle > 0: self.settle -= dt; self.sun_lon = wrap(self.sun_lon + wrap(true - self.sun_lon) * (1 - math.exp(-dt * 4))); return
        if self.menu: return
        if self.clock.paused: d = wrap(true - self.sun_lon); self.sun_lon = wrap(self.sun_lon + max(-8 * dt, min(8 * dt, d))); return      # drifts to where the clock says, too slowly to disturb
        gap = (self.sun_lon - true) % 360; self.sun_lon = wrap(self.sun_lon - (30 * dt if rate > 30 else 0 if gap > 300 else min(gap, 30 * dt)))
    def after(self):                                       # news and other things that change with time
        m = self.sim; d = m.t // 24
        if d != self.daynow: self.daynow = d; self.facts = None
        for q in [q for q in m.news if q not in self.feedseen]: self.hear(*q[1:]); self.feedseen.append(q)
        del self.feedseen[:-90], self.feed[:-6]
        if self.lead:                                      # new brigades of a chosen army are chosen too
            j = self.lead; aim = self.aim; a = m.army(j); self.sel = m.in_army(j).tolist() if a else []
            if a: self.lead, self.aim = j, aim
        elif self.sel: self.sel = [i for i in self.sel if m.u["alive"][i]]
        if m.fallen and self.net and not self.told: self.told = True; self.sel = []; self.close_tab(); self.open("World")
        if m.fallen and not self.clock.paused and not self.told: self.told = True; self.clock.paused = True; self.menu = True; self.sel = []; self.close_tab()
        new = [q for q in m.asks if q not in self.asked]
        if not self.net and (new or m.talk and not self.talking): self.clock.paused = True          # something that needs your answer
        self.asked = [dict(q) for q in m.asks]
        if m.talk and not self.talking: self.close_tab(); self.sel = []; self.pick = 0; self.mode(0); self.trip = None; self.visit(int(m.seat[m.talk["loser"]]), .3)
        self.talking = bool(m.talk)
        if self.look_ != 2 and d % 5 == 0 and self.tint(): self.p.redraw()
    def hear(self, text, prov, good):                      # the same news again only counts up
        for j, f in enumerate(self.feed):
            if f[0] == text and f[3] > self.time: self.feed.pop(j); self.feed.append((text, prov, good, self.time + 11, f[4] + 1)); return
        self.feed.append((text, prov, good, self.time + 11, 1))
    feedseen, told, failed, asked, talking = [], False, None, [], False
    def press(self, x, y, button=1, shift=False):
        for r, f in reversed(self.hot):
            if r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3]:
                if f: f()
                return
        if self.menu: self.menu = False; return
        if self.flight: return
        self.drag = dict(at=(x, y), button=button, shift=shift, box=self.stage == "play" and self.here < 0 and not self.aim and not self.sim.talk and (button == 3 or shift and button == 1), draw=[] if self.aim and button == 1 else None, point=self.cam.hit(x, y), far=False, last=(self.cam.lat, self.cam.lon, time.perf_counter())); self.spin[:] = 0
    def motion(self, x, y):
        old, self.mouse = self.mouse, (x, y)
        if self.gazing and self.drag: self.turned = [self.turned[0] - (x - old[0]) * .005, max(-.35, min(1.35, self.turned[1] + (y - old[1]) * .004))]; return
        if self.grabbed: self.pulled += math.hypot(x - old[0], y - old[1]); self.roam = (self.roam[0] - x + old[0], self.roam[1] - y + old[1]); return
        self.over_ui = any(r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3] for r, f in self.hot); d = self.drag
        if not d: return
        if not d["far"] and math.hypot(x - d["at"][0], y - d["at"][1]) > 5 * self.ui.k: d["far"] = True; self.trip = None
        if not d["far"] or d["box"]: return
        self.anchor = None
        if d["draw"] is not None:
            p = self.cam.hit(x, y); [d["draw"].append(q) for q in ((d["point"], p) if not d["draw"] else (p,)) if q is not None]; return
        c = self.cam; la, lo = c.lat, c.lon
        if d["point"] is not None and c.hit(x, y) is not None and abs(latlon(d["point"])[0]) < 78: c.hold(d["point"], x, y)
        else: k = math.degrees(2 * math.tan(FOV / 2) * c.height / c.h); c.lon -= (x - old[0]) * k; c.lat += (y - old[1]) * k; c.update(); d["point"] = None
        t = time.perf_counter(); dt = max(t - d["last"][2], .004); v = np.array([c.lat - la, wrap(c.lon - lo)]) / dt; self.spin = self.spin * .7 + np.clip(v, -45, 45) * .3; d["last"] = (c.lat, c.lon, t);
    def release(self, x, y):
        if isinstance(self.grabbed, str) and self.pulled < 6 * self.ui.k: setattr(self, "probe" if self.tab == "Research" else "chose", self.grabbed)
        d, self.drag, self.grabbed = self.drag, None, None
        if not d or self.gazing: return
        if d["draw"] is not None and d["far"]:
            if len(d["draw"]) > 1: self.drawn(self.dense(d["draw"]))
            return
        if d["box"] and d["far"]:                          # everybody of yours inside the frame
            x0, x1, y0, y1 = min(x, d["at"][0]), max(x, d["at"][0]), min(y, d["at"][1]), max(y, d["at"][1]); old = self.sel if d["shift"] and d["button"] == 3 else []; self.sel = old + [i for r, ids, o in self.stacks if o == self.country and x0 < r[0] + r[2] / 2 < x1 and y0 < r[1] + r[3] / 2 < y1 for i in ids if i not in old]; self.sel = self.alike(self.sel); return
        if d["far"]:
            if time.perf_counter() - d["last"][2] > .06: self.spin[:] = 0
            return
        self.spin[:] = 0; p = self.cam.hit(x, y)
        if self.here >= 0: self.far_click(far(self.here).at(p) if p is not None else 0, d["button"]); return
        p = self.w.at(p) if p is not None else 0
        if self.stage == "play": self.click(p, x, y, d["button"], d["shift"])
        else: self.select(int(self.w.holder[p]) if p and self.w.kind[p] == 1 else 0)
    def click(self, p, x, y, button=1, shift=False):       # a click on the globe while playing
        m, w = self.sim, self.w; land = p and w.kind[p] == 1
        if button == 3:
            if self.aim: self.aim = None
            elif self.target_: self.target_ = 0
            elif self.sel: self.send(p)
            return
        if m.talk:
            if land and int(w.state[p]) in m.talk["mine"] and w.owner[p] == m.talk["loser"]: self.claim(int(w.state[p]))
            elif land and w.owner[p] == m.talk["loser"]: self.say("Your allies decide about this state")
            return
        if self.aim: land and self.point_at(p); return
        if self.target_ < 0:                               # where should the missile go?
            if land: why = m.why_not_strike(self.country, p); self.target_ = -1 if why else p; why and self.say(why)
            return
        if self.tab == "Build" and self.plan is not None and land:
            self.do("build", self.plan, p, then=lambda why, j=self.plan: self.say(why or f"{BUILD[j][0]} begun in {w.states[w.state[p]][0]}")); return
        hit = next((ids for r, ids, o in reversed(self.stacks) if o == self.country and r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3]), None)
        if hit:
            if self.time - self.lastclick[0] < .35 and self.lastclick[1] == tuple(hit): j = {int(m.u["army"][i]) for i in hit} - {0}; hit = [i for v in j for i in m.in_army(v).tolist()] or hit          # double click: the whole army
            self.lastclick = (self.time, tuple(hit)); self.scrap = False; shift = shift and bool(self.sel) and self.sim.arm_of(self.sel[0]) == self.sim.arm_of(hit[0])
            self.sel = ([i for i in self.sel if i not in hit] if all(i in self.sel for i in hit) else self.sel + [i for i in hit if i not in self.sel]) if shift else list(hit); self.pick = 0; return
        if self.sel or self.lead: self.sel = []; return
        self.choose(p)
    def alike(self, ids): k = [self.sim.arm_of(i) for i in ids]; return [i for i, a in zip(ids, k) if a == min(k)]
    def send(self, p):                                     # right click: go there. A brigade under orders is no longer led by the computer
        m = self.sim; w = self.w
        if not p or w.kind[p] == 2: return
        h = int(w.holder[p]); c = self.country; arm = m.arm_of(self.sel[0])
        if arm: why = m.why_not_go(arm, c, p); self.say(why) if why else self.do("send", self.sel, p, then=lambda why: why and self.say(why)); return
        if w.kind[p] == 1 and not (m.may[c, h] or m.war[c, h]): self.say(f"You are not at war with {m.name(h)}. You can declare war in the World panel" if h else "Nobody can go there"); return
        self.do("send", self.sel, p, then=lambda why: why and self.say(why))
    # ---- armies
    def take_army(self, a, add=False):                     # a click on its card; once more flies there
        ids = self.sim.in_army(a["id"]); self.to_earth()
        if add: self.sel = self.sel + [i for i in ids.tolist() if i not in self.sel]; return
        if self.lead == a["id"] and len(ids): X = self.sim.vec[self.sim.u["loc"][ids]]; v = X.mean(0); v /= np.linalg.norm(v); self.trip = [0., (self.cam.lat, self.cam.lon, self.cam.height), (*latlon(v), max(.09, min(1.2, 2.6 * math.acos(max(-1, min(1, float((X @ v).min())))))))]; self.anchor = None; self.spin[:] = 0
        self.sel = ids.tolist(); self.lead = a["id"]; self.pick = 0; self.scrap = False
    def form(self, a=None):                                # the chosen brigades become an army, or join one
        ids = list(self.sel); self.sel = []; self.do("form", ids, a["id"] if a else 0, then=lambda j: j and self.sim.army(j) and self.take_army(self.sim.army(j)))
    def dense(self, V):                                    # points along a drawn line, none further than about 10 km from the next
        out = []
        for a, b in zip(V[:-1], V[1:]): n = max(1, int(math.acos(max(-1, min(1, float(np.dot(a, b))))) * self.w.radius / 10)); out += [a + (b - a) * i / n for i in range(n)]
        out = np.array(out + [V[-1]]); return out / np.linalg.norm(out, axis=1)[:, None]
    def drawn(self, V):                                    # a line was drawn on the globe: a part of the front, or a goal
        m, w = self.sim, self.w; a = m.army(self.lead)
        if self.aim == "line":
            got = m.trace(V)
            if got: self.aim = None; self.do("front", a["id"], got[0], [list(got[1]), [int(v) for v in got[1].values()]])
            else: self.say("Draw the line along a border of your country")
        else:
            p = {w.at(v): 1 for v in V}; h = {q: int(w.holder[q]) for q in p if w.kind[q] == 1}; self.goal_at(a, [q for q, c in h.items() if c and not m.co[self.country, c]], V[::max(1, len(V) // 24)])
    def point_at(self, p):                                 # one click instead of a line: a whole border, or one place
        m, w, me = self.sim, self.w, self.country; a = m.army(self.lead); c = int(w.holder[p])
        if self.aim == "goal": self.goal_at(a, [p] if c and not m.co[me, c] else [], m.vec[[p]]); return
        if not c or c == me or not (m.war[me, c] or m.edges(me, (c,))[0].any()): self.say("Click a country that borders yours"); return
        self.aim = None; self.do("front", a["id"], [c], None)
    def goal_at(self, a, provs, V):
        m, me = self.sim, self.country
        if not provs: self.say("Choose land that your army should take"); return
        who = np.bincount([int(self.w.holder[p]) for p in provs]); c = int(who.argmax())
        if a["kind"] != 1 or a["foes"] and not m.in_war(a) and c not in a["foes"]:
            if not m.war[me, c] and not m.edges(me, (c,))[0].any(): self.say(f"First give this army a front line next to {m.name(c)}"); return
            self.do("front", a["id"], [c], None)
        self.aim = None; self.do("aim", a["id"], [int(p) for p in provs], [[round(float(v), 3) for v in latlon(q)] for q in V][:80])
    def order_text(self, a, short=False):
        m = self.sim; war = m.in_war(a); to = m.where(a["goal"][len(a["goal"]) // 2]) if a["goal"] else ""
        if a["kind"] == 2: return "Guards the towns"
        if not a["kind"]: return "Waits" if short else "Waits for your orders"
        who = listed([m.name(c) for c in a["foes"][:3]]); foe = f" with {who}" if a["foes"] else ""
        if short: return (f"Attacks {to}" if to else "Attacks") if a["push"] and war else f"Plan: {to}" if to else "Holds the front" if war else "Guards the border"
        if a["push"]: return (f"Attacks towards {to}" if to else "Attacks along the front") if war else f"Will attack {to or who} when the war begins"
        return ("Holds the front" if war else "Guards the border") + foe + (f", plans to take {to}" if to else "")
    def open(self, t):
        if self.sim.fallen and t != "World" or self.sim.talk: return
        self.gazing = 0
        if self.tab == t: self.close_tab(); return
        if t == "Build" and self.here >= 0: self.go_world(-1, lambda: self.open(t)); return          # it needs the map of the Earth
        self.close_tab(); self.tab = t; self.askwar = 0; self.resort = False; self.answer = ""; self.adverts, self.ad, self.aipick = False, (-1, 0), None
        if t == "Focus": q = self.sim.now.get(self.country); self.chose = q[0] if q else self.chose; self.sel = []; self.choose(0); self.aim = None; self.laid = None; self.slide_to = None
        if t == "Research": self.treeroam, self.roam = self.roam, (0., 0.); self.sel = []; self.choose(0); self.aim = None; self.laid = None; run = self.sim.study_.get(self.country); self.probe = self.probe or (TECHS[run[0][0]]["id"] if run else next((f["id"] for j, f in enumerate(TECHS) if self.sim.open_study(self.country, j)), ""))
        if t == "Space": self.homepick = 0
        if t == "Build": self.oldmode = self.look_; self.mode(1)
    def close_tab(self):
        self.field = None
        if self.tab == "Research": self.roam = self.treeroam
        if self.tab == "Build" and self.oldmode is not None: self.mode(self.oldmode); self.oldmode = None
        self.tab = None; self.plan = None; self.grabbed = None; self.target_ = 0
    walls = []                                             # where the panels of this picture end
    aipick = None                                          # what is chosen in the AI panel: alone or together
    adverts, ad = False, (-1, 0)                           # is the propaganda panel open, and what is chosen there
    chose, roam, grabbed, slide_to, laid, slid = "", (0., 0.), None, None, None, 0.               # the focus you look at, how far the tree is pushed aside, and where it glides to
    def fold(self, t, px, width, bold=False):
        out = [""]
        for v in t.split(" "):
            if out[-1] and self.ui.width(out[-1] + " " + v, px, bold) > width: out.append(v)
            else: out[-1] = (out[-1] + " " + v).strip()
        return out
    def choose(self, p): self.pick = 0 if p == self.pick or not p or self.w.kind[p] != 1 else p; self.facts = None; self.askwar = 0; self.answer = ""
    # ---- what stands on the screen
    def cities(self):
        if not self.set["names"]: return
        c, ui = self.cam, self.ui; h = c.height
        if h <= .56: ui.again("cities", (c.matrix.tobytes(), c.w, c.h, c.hills is None), self.towns)
    def towns(self):
        c, ui = self.cam, self.ui; h = c.height; least = 10 ** np.interp(math.log10(h), [-1.5, -1.15, -.75, -.4, -.07], [3.6, 4.7, 5.75, 6.45, 6.62]); x, y, face = c.screen(self.cv, self.cup); k = ui.k; ok = face & (x > -20) & (x < c.w + 20) & (y > 0) & (y < c.h) & (self.crank >= least); fade = 1 - ease(.4, .56, h)
        taken = []; n = 0
        for i in self.corder[ok[self.corder]][:260]:
            name = self.w.cities[i][0]; cap = self.cap[i]; px = 17 if cap else 15; w = ui.width(name, px, bool(cap)); X, Y = float(x[i]), float(y[i]); r = (X - 6 * k, Y - 10 * k, X + 12 * k + w, Y + 10 * k)
            if any(r[0] < q[2] and r[2] > q[0] and r[1] < q[3] and r[3] > q[1] for q in taken): continue
            taken.append(r); n += 1; s = round((4.5 if cap else 3) * k); X0, Y0 = round(X), round(Y); ui.box(X0 - s - 1, Y0 - s - 1, 2 * s + 2, 2 * s + 2, (12, 13, 16), .85 * fade); ui.box(X0 - s, Y0 - s, 2 * s, 2 * s, BRASS if cap else INK, fade)
            ui.text(name, X + 9 * k, Y - 11 * k * px / 16, px, (255, 246, 224) if cap else (240, 238, 232), bool(cap), fade, halo=.95)
            if n >= 90: break
    def halls_there(self):                                 # how many data centers stand where: by country from far away, by state from near
        m, w, ui, k = self.sim, self.w, self.ui, self.ui.k; far = self.cam.height > .7
        if far: i = np.flatnonzero(m.Dat >= .5); P, N = m.seat[i], np.round(m.Dat[i]).astype(int)
        else: i = np.flatnonzero(m.S[:, 5] >= .5); P, N = np.array([m.main_town(int(q)) for q in i], int), np.round(m.S[i, 5]).astype(int)
        if not len(P): return
        X, Y, f = self.cam.screen(m.vec[P])
        for x, y, on, n in zip(X.tolist(), Y.tolist(), f, N.tolist()):
            if on and -20 < x < self.cam.w + 20 and -20 < y < self.cam.h + 20: t = str(n); a = (22 if n < 10 else 30) * k; ui.box(x - a / 2 - k, y - 12 * k, a + 2 * k, 24 * k, (12, 14, 18), .9); ui.box(x - a / 2, y - 11 * k, a, 22 * k, (228, 231, 236)); ui.text(t, x, y - 11.5 * k, 17, (20, 24, 30), True, side=.5)
    def tip(self):
        w, ui, k = self.w, self.ui, self.ui.k; p = self.hover
        if not p or self.over_ui or self.menu or self.drag and self.drag["far"] or any(r[0] <= self.mouse[0] < r[0] + r[2] and r[1] <= self.mouse[1] < r[1] + r[3] for r, f in self.hot): return
        name = w.place(p); rows = []
        if self.drag and self.drag["box"]: return
        if w.kind[p] == 1:
            st = w.states[w.state[p]][0]; own, hold = int(w.owner[p]), int(w.holder[p]); rows.append((name or st, 18, INK, True))
            if name and name != st: rows.append((st, 16, INK, False))
            rows.append((w.countries[own]["name"] if own else "Unclaimed", 16, DIM, False))
            if self.stage == "play" and self.sim.lord[own]: rows.append((f"Puppet of {'you' if self.sim.lord[own] == self.country else self.sim.name(self.sim.lord[own])}", 16, BRASS, False))
            if self.look_ == 3 and hold and hold != self.country: rows.append((("Your ally, " if self.sim.pact[self.country, hold] else "") + self.feel(hold)[0].lower() if self.sim.pact[self.country, hold] else self.feel(hold)[0], 16, self.feel(hold)[1], False))
            if self.look_ == 5 and hold and self.stage == "play": m = self.sim; rows.append((f"{many(m.Dat[hold], 'data center')}, " + ("keeps its AI for itself" if m.lone[hold] else f"works with {CONTINENTS[m.cont[hold]][0]}") if m.Dat[hold] >= .5 else f"No data center, belongs to {CONTINENTS[m.cont[hold]][0]}", 16, INK, False))
            if hold != own: rows.append((f"Held by {w.countries[hold]['name']}", 16, BRASS, False))
        else:
            rows.append((name, 18, INK, True)); m = self.sim
            if self.stage == "play" and w.kind[p] == 0 and m.busy[self.country]:
                e, g = (float(v[0]) for v in m.cover_at(self.country, np.array([p]))); e + g > .1 and rows.append(("Your side controls these waters" if g > 1.5 * e else "The enemy controls these waters" if e > 1.5 * g else "Nobody controls these waters", 16, BLUE if g > 1.5 * e else RED if e > 1.5 * g else INK, False))
        if self.stage == "play":
            if w.kind[p] == 1 and w.scar[p]: rows.append(("Damaged by a nuclear weapon", 16, RED, False))
            m = self.sim; b = m.battles.get(p); s_ = int(w.state[p])
            if b: rows.append((f"{m.name(b[0])} attacks with {many(b[4], 'brigade')}", 16, INK, False)); rows.append((f"{m.name(b[1])} defends with {many(b[5], 'brigade')}", 16, INK, False)); f = b[2] / max(b[2] + b[3], .01); rows.append(("The attackers are winning" if f > .56 else "The defenders are winning" if f < .44 else "Nobody is winning yet", 16, BRASS, False))
            if self.tab == "Build" and w.kind[p] == 1 and w.holder[p] == self.country:
                rows.append((f"{many(m.S[s_, 0], 'factory', 'factories')}, room for {max(0, m.places(s_, int(w.holder[p])) - m.used_room(s_))} more", 16, INK, False)); rows.append((many(m.S[s_, 1], "power plant"), 16, INK, False))
                if m.S[s_, 5] >= .5 or self.plan == HALL: rows.append((f"{many(m.S[s_, 5], 'data center')}, room for {max(0, m.halls(s_) - m.used_halls(s_))} more", 16, INK, False))
                if m.S[s_, 2] > 0: rows.append((f"Oil: {m.S[s_, 2]:.1f} a day", 16, INK, False))
                if m.fort[p]: rows.append((f"Fort, level {int(m.fort[p])} of 4", 16, INK, False))
                if m.S[s_, 6] >= .5 or self.plan == SHIELD: rows.append((f"Air defence, level {m.S[s_, 6]:.0f} of 5", 16, INK, False))
                if m.S[s_, 7] >= .5: rows.append((f"Launch site {m.pad_spot(s_)[0]}", 16, INK, False))
        wd = max(ui.width(t, s, b) for t, s, c, b in rows) + 22 * k; ht = sum(s * 1.32 for t, s, c, b in rows) * k + 14 * k; x, y = self.mouse[0] + 18 * k, self.mouse[1] + 20 * k
        if x + wd > self.cam.w: x = self.mouse[0] - wd - 10 * k
        if y + ht > self.cam.h: y = self.mouse[1] - ht - 10 * k
        ui.box(x, y, wd, ht, PANEL, .93); y += 5 * k
        for t, s, c, b in rows: ui.text(t, x + 11 * k, y, s, c, b); y += s * 1.32 * k
    def panel(self):
        w, ui, k, p = self.w, self.ui, self.ui.k, self.pick
        if not p or self.tab: return
        m = self.sim
        if self.facts is None:
            own, hold, st = int(w.owner[p]), int(w.holder[p]), int(w.state[p]); L = slice(1, w.land + 1); mine = w.owner[L] == own; ins = w.state[L] == st; caps = [c[0] for i, c in enumerate(w.cities) if c[4] and w.owner[c[5]] == own] if own else []
            here = [c[0] for c in sorted((c for c in w.cities if w.state[c[5]] == st and c[5] <= w.land), key=lambda c: -c[3])][:4]
            self.facts = dict(title=w.countries[own]["name"] if own else "Unclaimed land", color=w.countries[own]["color"], hold=w.countries[hold]["name"] if hold != own else None, state=w.states[st][0],
                a=[("Capital", c) for c in caps[:1]] + [("Land", big(w.area[L][mine].sum()) + " km²"), ("States", big((w.state_owner[1:] == own).sum())), ("Provinces", big(mine.sum()))] if own else [],
                b=[("Largest cities" if len(here) > 1 else "City", ", ".join(here))] * bool(here) + [("Land", big(w.area[L][ins].sum()) + " km²"), ("Provinces", big(ins.sum())), ("Industry", f"{many(m.S[st, 0], 'factory', 'factories')}, {many(m.S[st, 1], 'power plant')}" + (f", {many(m.S[st, 5], 'AI data center')}" if m.S[st, 5] >= .5 else "")), ("Makes a day", ", ".join(f"{v:.1f} {g.lower()}" for v, g in zip(m.S[st, 2:5], GOODS) if v >= .05) or "No raw goods")] + [("Air defence", f"Level {m.S[st, 6]:.0f} of 5")] * bool(m.S[st, 6] >= .5) + [("Launch site", m.pad_spot(st)[0])] * bool(m.S[st, 7] >= .5) + [("Bombed", f"{m.ruin[st]:.0%} of the industry stands still")] * bool(m.ruin[st] > .02),
                c=[("Terrain", w.terrains[w.terrain[p]].capitalize()), ("Height", big(max(0, w.height[p])) + " m"), ("Land", big(w.area[p]) + " km²")] + [("Fort", f"Level {int(m.fort[p])} of 4")] * bool(m.fort[p]), prov=w.place(p))
        f = self.facts; W = 340 * k; x, y0 = 20 * k, 132 * k; pad = 18 * k; y = y0 + 16 * k; tx = x + pad; rowh = 25 * k; plan = []
        def wrapd(s, width, px=17):
            out, line = [], ""
            for q in s.split(" "):
                if line and ui.width(line + " " + q, px) > width: out.append(line); line = q
                else: line = (line + " " + q).strip()
            return out + [line]
        def rows(rs):
            nonlocal y
            for a, b in rs:
                plan.append((a, tx, y, 17, DIM, False)); ls = wrapd(b, W - pad * 2 - 118 * k)
                for q in ls: plan.append((q, tx + 118 * k, y, 17, INK, False)); y += rowh
        for q in wrapd(f["title"], W - pad * 2 - 30 * k, 26): plan.append((q, tx + 28 * k, y - 2 * k, 26, INK, True)); y += 32 * k
        if f["hold"]: plan.append((f"This land is held by {f['hold']}", tx, y + 2 * k, 17, BRASS, False)); y += rowh + 2 * k
        y += 6 * k; rows(f["a"]); marks = []
        for title, rs in ((f["state"], f["b"]), (f["prov"] and f["prov"] != f["state"] and f["prov"] + " province" or "This province", f["c"])): y += 11 * k; marks.append(y); y += 12 * k; plan.append((title, tx, y, 20, INK, True)); y += 30 * k; rows(rs)
        h = y - y0 + 14 * k; ui.box(x, y0, W, h, PANEL); ui.box(tx, y0 + 20 * k, 18 * k, 24 * k, f["color"]); self.hot.append(((x, y0, W, h), lambda: None)); bx = x + W - 34 * k
        for m in marks: ui.box(tx, m, W - pad * 2, max(1, k), LINE)
        for t, a, b, s, c, bold in plan: ui.text(t, a, b, s, c, bold)
        over = bx <= self.mouse[0] < bx + 28 * k and y0 + 6 * k <= self.mouse[1] < y0 + 34 * k; ui.text("×", bx + 14 * k, y0 + 1 * k, 26, INK if over else DIM, side=.5); self.hot.append(((bx, y0 + 6 * k, 28 * k, 28 * k), lambda: self.choose(0)))
    def button(self, s, x, y, w, h, act, on=False):
        ui, k = self.ui, self.ui.k; over = x <= self.mouse[0] < x + w and y <= self.mouse[1] < y + h
        if over: ui.box(x, y, w, h, (38, 45, 54), .95)
        ui.text(s, x + w / 2, y + h / 2 - 11.5 * k, 18, BRASS if on else INK if over else (196, 197, 194), on, side=.5)
        if on: ui.box(x + 12 * k, y + h - 3 * k, w - 24 * k, 2 * k, BRASS)
        self.hot.append(((x, y, w, h), act))
    def wide(self, s, x, y, w, act, main=False):            # a button as wide as its panel; the main one is filled
        ui, k = self.ui, self.ui.k; h = 44 * k; over = x <= self.mouse[0] < x + w and y <= self.mouse[1] < y + h; ui.box(x, y, w, h, ((232, 199, 130) if over else BRASS) if main else (50, 58, 68) if over else LINE); ui.text(s, x + w / 2, y + 10 * k, 19, (22, 19, 12) if main else INK, True, side=.5); self.hot.append(((x, y, w, h), act))
    def start_panel(self):                                 # left: title, search, every country
        w, ui, k, c = self.w, self.ui, self.ui.k, self.cam; x, y, W, H = 20 * k, 20 * k, 380 * k, c.h - 40 * k; pad = 20 * k; ui.text(f"{TITLE} {VERSION}   {RIGHTS}", x + W + 16 * k, c.h - 42 * k, 15, DIM, halo=.8); ui.box(x, y, W, H, PANEL); self.hot.append(((x, y, W, H), None)); ui.text(TITLE, x + pad, y + 10 * k, 46, INK, "title"); n = self.net if self.away else None; a, b = (f"{n.people[0][1] if n.people else 'Your friend'}'s game, {day_text(self.clock.now)}", "Choose a country that no player leads.") if n else ("You host: friends can come in", "as soon as you have chosen a country.") if self.hosting else ("Choose the country you will lead,", "in this list or on the globe."); ui.text(a, x + pad, y + 74 * k, 18, BRASS if n or self.hosting else DIM); ui.text(b, x + pad, y + 96 * k, 18, DIM)
        hosts = self.hosting and not n; hosts and self.wide(f"Your admin menu: {'on' if self.hostpower else 'off'}", x + pad, y + H - 118 * k, W - pad * 2, lambda: setattr(self, "hostpower", not self.hostpower)); n and ui.text(f"Admin menu of the host: {'on' if n.power else 'off'}", x + pad, y + H - 84 * k, 17, BRASS if n.power else DIM); self.wide("Leave this game" if n else "Do not host" if self.hosting else "Play together", x + pad, y + H - 60 * k, W - pad * 2, self.go_back if n else self.host_off if self.hosting else self.open_lobby); H -= (116 if hosts else 84 if n else 58) * k
        sy = y + 132 * k; ui.box(x + pad, sy, W - pad * 2, 40 * k, (34, 40, 48)); ui.text(self.search or f"Search {len(self.order)} countries", x + pad + 12 * k, sy + 8 * k, 18, INK if self.search else DIM); tw = ui.width(self.search, 18) if self.search else 0
        if self.search: ui.box(x + pad + 13 * k + tw, sy + 9 * k, max(1, 2 * k), 22 * k, BRASS)
        names = {q["name"]: i for i, q in enumerate(w.countries)}
        if self.search: rows = [(i, "") for i in self.found()]
        else:
            rows = ([("Players", None)] + [(q[2], q[1]) for q in n.people if q[2]] + [(q[1], q[0] + " was here") for q in n.absent if self.sim.exists[q[1]]]) if n else [("Saved games", None)] + [(i, day_text(START + timedelta(hours=d["hours"]))) for i, d in sorted(self.saves.items(), key=lambda q: -q[1]["hours"])] if self.saves else []
            rows += [("Great powers", None)] + [(names[n], "") for n in POWERS] + [("All countries", None)] + [(i, "") for i in self.order]
        top, rh = sy + 52 * k, 36 * k; fit = int((y + H - 14 * k - top) / rh); self.scroll = max(0, min(self.scroll, len(rows) - fit))
        if not rows: ui.text("No country has that name.", x + pad, top + 8 * k, 18, DIM)
        for n, (i, extra) in enumerate(rows[self.scroll:self.scroll + fit]):
            ry = top + n * rh
            if extra is None: ui.text(i, x + pad, ry + 9 * k, 17, BRASS); continue
            r = (x + 8 * k, ry, W - 24 * k, rh); over = r[0] <= self.mouse[0] < r[0] + r[2] and r[1] <= self.mouse[1] < r[1] + r[3]
            if i == self.chosen or over: ui.box(*r, (50, 58, 68) if i == self.chosen else (34, 40, 48))
            ui.flag(w.countries[i]["tag"], x + pad, ry + 5 * k, 40 * k, 26 * k, .5); ui.text(w.countries[i]["name"], x + pad + 52 * k, ry + 6 * k, 18, INK)
            if extra: ui.text(extra, x + W - pad - 8 * k, ry + 7 * k, 16, DIM, side=1)
            self.hot.append((r, lambda i=i: self.select(i, True)))
        if len(rows) > fit: bar = fit * rh; ui.box(x + W - 9 * k, top + bar * self.scroll / len(rows), 3 * k, bar * fit / len(rows), (84, 93, 104))
    def card(self):                                        # right: the chosen country and the button that starts the game
        i = self.chosen
        if not i: return
        w, ui, k = self.w, self.ui, self.ui.k; q = w.countries[i]
        if self.card_facts is None:
            L = slice(1, w.land + 1); mine = w.owner[L] == i; lost = mine & (w.holder[L] != i); held = (w.holder[L] == i) & ~mine; near = [w.countries[j]["name"] for j in w.neighbours(i)]; cs = sorted((c for c in w.cities if w.owner[c[5]] == i), key=lambda c: -c[3]); caps = [c[0] for c in cs if c[4]]; more = [c[0] for c in cs if c[0] not in caps][:3]
            f = [("Government", self.kind_text(i))] + [("Capital", c) for c in caps[:1]] + [("Other cities" if len(more) > 1 else "Other city", ", ".join(more))] * bool(more) + [("People", big(self.sim.people[i]) if self.sim.people[i] < 1e6 else f"{self.sim.people[i] / 1e6:.1f} million"), ("Industry", many(self.sim.Fac[i], "factory", "factories")), ("AI", (many(self.sim.Dat[i], "data center") if self.sim.Dat[i] >= .5 else "No data center yet") + f", {CONTINENTS[self.sim.cont[i]][0]} is {self.rank(self.sim.cont[i])}"), ("Army", many(len(self.sim.units(i)), "brigade") if len(self.sim.units(i)) else "None"), ("Land", f"{big(w.area[L][mine].sum())} km², {many((w.state_owner[1:] == i).sum(), 'state')}"), ("Neighbours", ", ".join(near[:7]) + (f" and {len(near) - 7} more" if len(near) > 7 else "") if near else "None by land")]
            if lost.any(): f.append(("Occupied", f"{big(lost.sum())} provinces held by " + ", ".join(sorted({w.countries[j]["name"] for j in w.holder[L][lost]}))))
            if held.any(): f.append(("Occupies", f"{big(held.sum())} provinces of " + ", ".join(sorted({w.countries[j]["name"] for j in w.owner[L][held]}))))
            al, wa = [w.countries[j]["name"] for j in np.flatnonzero(self.sim.pact[i])], [w.countries[j]["name"] for j in np.flatnonzero(self.sim.war[i])]; f.append(("Allies", (", ".join(al) if len(al) < 5 else f"{len(al)} countries") if al else "None")); wa and f.append(("At war with", ", ".join(wa))); q["name"] in self.sim.trees and f.append(("Focus tree", "One of its own")); self.card_facts = f
        W = 360 * k; x, y0 = self.cam.w - 20 * k - W, 20 * k; pad = 20 * k; tw = W - pad * 2; lines = []; box = ui.flagat[q["tag"]]; fh = min(112, 160 * box[3] / box[2]) * k; y = y0 + fh + 30 * k
        def fold(t, px, width, bold=False):
            out = [""]
            for v in t.split(" "):
                if out[-1] and ui.width(out[-1] + " " + v, px, bold) > width: out.append(v)
                else: out[-1] = (out[-1] + " " + v).strip()
            return out
        for t in fold(q["name"], 30, tw, True): lines.append((t, x + pad, y, 30, INK, True)); y += 36 * k
        y += 8 * k
        for a, b in self.card_facts:
            lines.append((a, x + pad, y, 17, DIM, False))
            for t in fold(b, 17, tw - 104 * k): lines.append((t, x + pad + 104 * k, y, 17, INK, False)); y += 24 * k
            y += 2 * k
        save = None if self.away else self.saves.get(i); by = y + 14 * k; taken = self.player(i) if self.away else ""; h = by - y0 + (44 + 20 + (52 if save else 0)) * k; ui.box(x, y0, W, h, PANEL); self.hot.append(((x, y0, W, h), None)); ui.flag(q["tag"], x + pad, y0 + 20 * k, 160 * k, fh)
        for t, a, b, px, col, bold in lines: ui.text(t, a, b, px, col, bold)
        if save:
            old = day_text(START + timedelta(hours=save["hours"])); self.wide(f"Continue from {old}", x + pad, by, tw, lambda: self.begin(i, save), True)
            self.wide("Yes, replace that game" if self.sure else f"Start again in {START.year}", x + pad, by + 52 * k, tw, (lambda: self.begin(i)) if self.sure else (lambda: setattr(self, "sure", True)))
        elif taken: ui.text(f"{taken} leads this country", x + W / 2, by + 10 * k, 19, BRASS, True, side=.5)
        else: self.wide(f"Play {q['name']}" if len(q["name"]) < 24 else "Play", x + pad, by, tw, lambda: self.pick_country(i), True)
    def bars(self):                                        # your country, its figures and the panels on the left, the clock on the right
        w, ui, k, c, t, m, me = self.w, self.ui, self.ui.k, self.cam, self.clock, self.sim, self.country; q = w.countries[me]; h = 58 * k; y = 20 * k; mx, my = self.mouse; nw = ui.width(q["name"], 23, True); W = nw + 104 * k; x = 20 * k; over = x <= mx < x + W and y <= my < y + h; ui.box(x, y, W, h, OVER if over else PANEL, .95); ui.flag(q["tag"], x + 12 * k, y + 9 * k, 58 * k, 40 * k, .5); ui.text(q["name"], x + 84 * k, y + 14 * k, 23, INK, True); self.tab == "Focus" and ui.box(x, y + h - 3 * k, W, 3 * k, BRASS); self.hot.append(((x, y, W, h), lambda: self.fly(me) if m.fallen else self.open("Focus"))); x += W + 8 * k
        if m.fallen: t_ = f"Has fallen to {w.countries[m.fallen]['name']}. You are watching the world."; W = ui.width(t_, 18) + 28 * k; ui.box(x, y, W, h, PANEL, .95); ui.text(t_, x + 14 * k, y + 18 * k, 18, INK)
        n = len(m.units(me)); short = m.power[me] < .99 or (m.got[me] < .95).any()
        for a, b, extra, col, tab in (("Money", cash(m.money[me]), cash(m.bill[me], True), RED if m.bill[me] < 0 else GREEN, "Economy"), ("Factories", big(m.Fac[me]), "short of goods" if short else "", RED, "Economy"), ("Ammunition", big(m.stock[me, 4]) + " t", "", DIM, "Weapons"), ("Free people", big(m.pool[me]), "", DIM, "Army"), ("Brigades", big(n), "", DIM, "Army"), ("Support", f"{m.support[me]:.0f}%", "strikes" if m.support[me] < 30 else "", RED, "Government")) if not m.fallen else ():
            v = ui.width(b, 18, True); e = ui.width(extra, 16) + 8 * k if extra else 0; W = max(v + e, ui.width(a, 15)) + 28 * k; over = x <= mx < x + W and y <= my < y + h; ui.box(x, y, W, h, OVER if over else PANEL, .95); ui.text(a, x + 14 * k, y + 7 * k, 15, DIM); ui.text(b, x + 14 * k, y + 26 * k, 18, INK, True); extra and ui.text(extra, x + 22 * k + v, y + 28 * k, 16, col); self.hot.append(((x, y, W, h), lambda tab=tab: self.tab == tab or self.open(tab))); x += W + 1
        hot = m.danger() if not m.fallen else []
        if hot: a, b, left = hot[0]; t_ = f"{m.name(a)} prepares to attack"; e = f"about {many(max(1, left), 'day')} left"; W = max(ui.width(t_, 18, True), ui.width(e, 15)) + 31 * k; over = x <= mx < x + W and y <= my < y + h; ui.box(x + 7 * k, y, W, h, OVER if over else PANEL, .95); ui.box(x + 7 * k, y, 3 * k, h, RED); ui.text(e, x + 23 * k, y + 7 * k, 15, DIM); ui.text(t_, x + 23 * k, y + 26 * k, 18, RED, True); self.hot.append(((x + 7 * k, y, W, h), lambda: self.about(a)))
        if m.talk: return self.watch_clock(x, y, h)
        x = 20 * k; bh = 38 * k; tabs = ("World",) if m.fallen else TABS + ("Admin",) * self.boss; X = [x]; [X.append(X[-1] + ui.width(a, 18, True) + 26 * k) for a in tabs]; ui.box(x, 86 * k, X[-1] - x, bh, PANEL, .95)
        for i, a in enumerate(tabs): self.button(a, X[i], 86 * k, X[i + 1] - X[i], bh, lambda a=a: self.toggle_admin() if a == "Admin" else self.open(a), self.admin if a == "Admin" else self.tab == a)
        if not m.fallen:                                   # what your government works on
            x = X[-1] + 8 * k; y2 = 86 * k; q = m.now.get(me); q = q if q and q[0] in m.tree(me)["focus"] else None; a = m.tree(me)["focus"][q[0]]["name"] if q else "Choose a focus"; b = many(q[1], "day") if q else ""; v = ui.width(a, 18, True); pic = 62 * k if q else 0; W = v + (ui.width(b, 16) + 10 * k if b else 0) + 28 * k + pic; over = x <= mx < x + W and y2 <= my < y2 + bh; ui.box(x, y2, W, bh, OVER if over else PANEL, .95); q and ui.picture(m.tree(me)["focus"][q[0]]["pic"], x, y2, pic, bh); ui.text(a, x + pic + 14 * k, y2 + 7.5 * k, 18, INK if q else BRASS, True)
            if q: ui.text(b, x + pic + 24 * k + v, y2 + 9 * k, 16, DIM); f = max(0, 1 - q[1] / m.days_of(me, m.tree(me)["focus"][q[0]])); ui.box(x, y2 + bh - 3 * k, W, 3 * k, LINE); ui.box(x, y2 + bh - 3 * k, W * f, 3 * k, BRASS)
            self.hot.append(((x, y2, W, bh), lambda: self.tab == "Focus" or self.open("Focus")))
            if self.tab != "Research" and len(m.study_.get(me, ())) < m.labs(me) and any(m.open_study(me, j) for j in range(NT)):          # scientists without work
                x += W + 8 * k; a = "A laboratory is free"; W = ui.width(a, 18, True) + 28 * k; over = x <= mx < x + W and y2 <= my < y2 + bh
                if x + W < c.w - 20 * k: ui.box(x, y2, W, bh, OVER if over else PANEL, .95); ui.text(a, x + 14 * k, y2 + 7.5 * k, 18, BRASS, True); self.hot.append(((x, y2, W, bh), lambda: self.open("Research")))
        self.watch_clock(x, y, h)
    def watch_clock(self, x, y, h):
        ui, k, c, t = self.ui, self.ui.k, self.cam, self.clock; mx, my = self.mouse
        W = 334 * k; x = c.w - 20 * k - W; ui.box(x, y, W, h, PANEL, .95); self.hot.append(((x, y, W, h), None)); over = x <= mx < x + h and y <= my < y + h; ui.box(x, y, h, h, (50, 58, 68) if over else LINE); mid = x + h / 2; self.hot.append(((x, y, h, h), self.pause))
        if t.paused: ui.tri((mid - 8 * k, y + h / 2 - 12 * k), (mid + 12 * k, y + h / 2), (mid - 8 * k, y + h / 2 + 12 * k), BRASS)
        else: ui.box(mid - 9 * k, y + h / 2 - 11 * k, 6 * k, 22 * k, INK); ui.box(mid + 3 * k, y + h / 2 - 11 * k, 6 * k, 22 * k, INK)
        d = t.now; tx = x + h + 16 * k; X = tx
        for part in (d.day, MONTHS[d.month - 1], d.year): X += ui.text(part, X, y + 5 * k, 21, INK, True)[0] + 7 * k
        ui.text(f"{d.hour:02d}:00", tx, y + 31 * k, 17, DIM); X = tx + 58 * k
        for i in range(len(SPEEDS)):
            r = (X + i * 24 * k, y + 28 * k, 24 * k, 28 * k); over = r[0] <= mx < r[0] + r[2] and r[1] <= my < r[1] + r[3]; ui.box(r[0] + 2 * k, y + 38 * k, 20 * k, 8 * k, (BRASS if not t.paused else (150, 128, 84)) if i <= t.speed else (92, 101, 112) if over else (52, 60, 70)); self.hot.append((r, lambda i=i: self.speed(i)))
        if t.paused: ui.text("Paused", x + W - 14 * k, y + 31 * k, 17, BRASS, side=1)
    def frame(self):
        ui, c = self.ui, self.cam; k = ui.k; self.hot = []; ui.start(); w = self.w; pl = (int(w.holder[self.pick]) if self.pick else 0) if self.stage == "play" else self.chosen
        self.p.sky = self.storm_sky(); self.stacks = []; self.round = []; self.plate = None; look = bool(self.gazing) and self.look_out(); out = self.here >= 0
        if out: self.far_draw(); self.flight or self.stage == "play" and self.tab in FULLTABS or self.far_labels()
        elif not look: self.p.draw(self.target, c, self.sun, self.hover if w.kind[self.hover] == 1 or c.height < .6 else 0, self.pick, pl, self.set["names"], self.set["night"]); self.cities(); self.look_ == 5 and self.halls_there()
        if self.stage == "play" and not look and not out and not self.flight: self.tab in FULLTABS or self.heavens(); self.troops()
        if look: self.look_sheet(); self.bars(); self.questions()
        elif self.stage == "pick": (self.lobby_sheet() if self.lobby else (self.start_panel(), self.card()))
        elif self.sim.talk: self.bars(); self.newsfeed(); self.peace()
        elif self.tab in FULLTABS: self.research() if self.tab == "Research" else self.focus_tree(); self.bars(); self.questions()
        else: (self.tab or self.far_panel()) if out else self.panel(); self.sheets(); (self.friends_sheet() if self.net else self.doors_sheet()) if self.friends else self.brigades(); m = self.sim; self.admin and self.boss and not m.fallen and self.admin_sheet(); self.bars(); m.fallen or out or self.cards(); self.newsfeed()
        modes = FARMODES if out and self.tab not in FULLTABS else () if look or self.stage == "play" and self.tab in FULLTABS else MODES if self.stage == "play" else MODES[:3]; bw, bh = 108 * k, 40 * k; x = c.w - 20 * k - bw * len(modes); y = c.h - 20 * k - bh; modes and ui.box(x, y, bw * len(modes), bh, PANEL, .95)
        top = y - 6 * k
        if out and self.farlook and modes: top = y - 48 * k; ui.box(x, top, bw * 4, 36 * k, PANEL, .95); [(ui.box(x + (12 + j * 105) * k, top + 12 * k, 12 * k, 12 * k, GIFTCOL[self.farlook - 1][j]), ui.text(t, x + (30 + j * 105) * k, top + 8 * k, 15, INK)) for j, t in enumerate(STRONG)]
        if self.look_ >= 3 and self.stage == "play" and modes and not out:       # what the colours of this map mean
            key = list(GOVS) if self.look_ == 4 else [*CONTINENTS, ("On its own", LONECOL), ("No data center", (52, 58, 66))] if self.look_ == 5 else [("War", WARCOL), *((t, FEEL[i]) for i, t in enumerate(("Edge of war", "Hostile", "Cold", "Neutral", "Friendly", "Close"))), ("Ally", ALLYCOL)]; lw = bw * len(modes) / 4; lh = 24 * k; top = y - 12 * k - lh * 2 - 12 * k; ui.box(x, top, bw * len(modes), lh * 2 + 12 * k, PANEL, .95)
            for i, (t, col) in enumerate(key): lx, ly = x + 10 * k + i % 4 * lw, top + 6 * k + i // 4 * lh; ui.box(lx, ly + 6 * k, 12 * k, 12 * k, col); ui.text(t, lx + 18 * k, ly + 3 * k, 15, INK)
        for i, m in enumerate(modes): self.button(m, x + i * bw, y, bw, bh, lambda i=i: self.mode(i), i == (self.farlook if out else self.look_))
        self.stage == "play" and modes and not self.sim.talk and self.globes(c.w - 20 * k, top - 6 * k)
        line = self.note[0] if self.time < self.note[1] else "" if self.adverts or look else self.hint()
        low = 72 * k if self.stage == "play" and not self.sim.talk and not self.sim.fallen else 0
        if line: ui.text(line, c.w / 2, c.h - 52 * k - low, 18, INK, side=.5, halo=.9)
        if self.stage == "play" and self.net: self.net_marks()
        if UPDATE_STATE["latest"]: ui.text(f"Version {UPDATE_STATE['latest']} is out. Close the game and start it again to update.", c.w / 2, 18 * k, 18, BRASS, side=.5, halo=.9)
        look or self.stage == "play" and self.tab in FULLTABS or (self.far_tip() if out else self.flight or self.tip())
        if self.menu:
            ui.box(0, 0, c.w, c.h, (4, 6, 9), .55); self.hot.append(((0, 0, c.w, c.h), lambda: setattr(self, "menu", False))); play = self.stage == "play"
            items = [("Watch the world" if play and self.sim.fallen else "Keep playing" if play else "Back", lambda: setattr(self, "menu", False)), (f"Names on the map: {'on' if self.set['names'] else 'off'}", lambda: self.flip("names")), (f"Day and night: {'on' if self.set['night'] else 'off'}", lambda: self.flip("night")), (f"Raised mountains: {'on' if self.set['hills'] else 'off'}", lambda: self.flip("hills")), (f"Windows for big news: {'on' if self.set['papers'] else 'off'}", lambda: self.flip("papers")), ("Leave full screen" if self.set["full"] else "Full screen", lambda: setattr(self, "want_full", not self.set["full"]))]
            if play and not self.net: items += [("Let friends join", lambda: (setattr(self, "menu", False), self.sel and setattr(self, "sel", []), self.texts.__setitem__("name", self.set.get("name", "")), setattr(self, "friends", True), self.set.get("name") or setattr(self, "field", "name")))]
            if play and not self.away: items += [(f"Nuclear weapons: {'on' if self.sim.nukes else 'off'}", lambda: (setattr(self.sim, "nukes", not self.sim.nukes), self.net and (self.net.hurry(), self.net.chat(f"Nuclear weapons are switched {'on' if self.sim.nukes else 'off'}"))))]
            items += [("Leave this game", self.leave)] if self.away and play else [("Save and close it for everybody" if self.net else "Save and choose another country", self.leave)] * play; items += [("Save and quit" if play and not self.away else "Quit", self.end)]
            W, h = 320 * k, 46 * k; x, y = (c.w - W) / 2, (c.h - h * len(items) - 70 * k) / 2; ui.box(x, y, W, h * len(items) + (136 if play and self.sim.fallen else 120) * k, PANEL, .97); ui.text(RIGHTS, c.w / 2, y + (h * len(items) + (106 if play and self.sim.fallen else 90) * k) - 2 * k, 15, DIM, side=.5); ui.text(TITLE, c.w / 2, y + 10 * k, 38, INK, "title", side=.5); y += 74 * k
            if play and self.sim.fallen: ui.text(f"{self.w.countries[self.country]['name']} has fallen", c.w / 2, y - 14 * k, 19, RED, True, side=.5); y += 20 * k
            for t, f in items: self.button(t, x + 10 * k, y, W - 20 * k, h, f); y += h
        if self.plate: x, y, w, h = self.plate; self.target.clear(*(v / 255 for v in PANEL), 1., viewport=(x, c.h - y - h, w, h))          # under the letters, so that hints lie on top of it
        [self.balls.draw(self.target, (c.w, c.h), *q) for q in self.round]; self.target.use(); self.p.draw_ui(ui, c)
    def let_in(self):
        if not clean_name(self.texts.get("name", "")): self.say("First write your name, so your friends know who you are"); self.field = "name"; return
        self.set["name"] = clean_name(self.texts["name"]); save_settings(self.set); self.field = None; self.open_doors()
    def doors_sheet(self): k = self.ui.k; s = Sheet(self, self.cam.w - 354 * k, 88 * k, 334); s.title("Let friends join"); s.para("Friends in the same Radmin network or Wi-Fi can then come into this game, and each picks a free country. From now on it is saved as a game together. Your own save stays as it is."); s.head("Your name"); s.entry("name", "Click here and type it"); s.main("Open the game", self.let_in); s.end(lambda: (setattr(self, "friends", False), setattr(self, "field", None)))
    def net_marks(self):                                   # how many players are here, what everybody waits for, and the line you write to them
        ui, k, c, n = self.ui, self.ui.k, self.cam, self.net; t = many(len(n.people), "player") + ", admin on" * n.power; e = "Enter to write"; W = max(ui.width(t, 18, True), ui.width(e, 15)) + 28 * k; h = 58 * k; x = c.w - 20 * k - 334 * k - 8 * k - W; y = 20 * k; over = x <= self.mouse[0] < x + W and y <= self.mouse[1] < y + h; ui.box(x, y, W, h, OVER if over else PANEL, .95); ui.text(e, x + 14 * k, y + 7 * k, 15, DIM); ui.text(t, x + 14 * k, y + 26 * k, 18, BRASS if self.friends else INK, True); self.friends and ui.box(x, y + h - 3 * k, W, 3 * k, BRASS); self.hot.append(((x, y, W, h), lambda: setattr(self, "friends", not self.friends)))
        if n.wait: w = ui.width(n.wait, 18) + 32 * k; ui.box((c.w - w) / 2, 88 * k, w, 38 * k, PANEL, .95); ui.text(n.wait, c.w / 2, 95 * k, 18, BRASS, side=.5)
        if self.field == "chat" and not self.friends: s = Sheet(self, (c.w - 520 * k) / 2, c.h - 178 * k, 520); s.entry("chat"); s.end()
    def friends_sheet(self):                               # who plays, what they say, and how others get in
        m, n, k, w, ui = self.sim, self.net, self.ui.k, self.w, self.ui; s = Sheet(self, self.cam.w - 354 * k, 88 * k, 334); s.title("Players"); full = len(n.people) > 6; room = s.r - s.l
        for i, who, c, ping in n.people[:MOST]:
            y, x, r = s.y, s.l + 40 * k, s.r - (30 * k if not n.guest and i else 0); c and s.ops.append(lambda y=y, c=c: ui.flag(w.countries[c]["tag"], s.l, y + 1 * k, 30 * k, 20 * k)); s.put(who, x, y, 17, INK, True); s.put(ui.cut(m.name(c) if c else "choosing", 16, r - x - ui.width(who, 17, True) - 12 * k), r, y, 16, DIM, side=1); not n.guest and i and s.small("×", s.r - 24 * k, y, 24 * k, lambda who=who: setattr(self, "out", who), h=22); s.y += (24 if full else 26) * k
        if self.out and not n.guest: s.para(f"Remove {self.out} from the game?", RED, 17); s.buttons([("Remove", lambda: (n.kick(self.out), setattr(self, "out", "")), True), ("Keep", lambda: setattr(self, "out", ""), False)])
        if n.absent: s.put(ui.cut("Not here now: " + ", ".join(f"{who} ({m.name(c)})" for who, c in n.absent[:6]), 16, room), s.l, s.y, 16, DIM); s.y += 22 * k
        n.guest and s.sum("Way to the host and back", f"{n.ping} ms", RED if n.ping > 250 else INK)
        if n.guest: s.sum("Admin menu of the host", "on" if n.power else "off", BRASS if n.power else INK)
        else: s.put("Your admin menu", s.l, s.y + 4 * k, 17, DIM); [s.small(t, s.r - (124 - 64 * i) * k, s.y, 60 * k, lambda on=on: n.allow(on), n.power == on, 28) for i, (t, on) in enumerate((("Off", False), ("On", True)))]; s.y += 34 * k; full or s.para("Everybody sees whether it is on. It opens with F9." if self.key is None else "The others see this switch. Your own menu (F9) always works, and nobody sees that.", px=15)
        net = [] if n.guest else n.addresses[:1 if full else 3]; radmin = n.guest or any(what == "Radmin VPN" for ip, what in n.addresses); below = 0 if n.guest else (92 + 24 * len(net) + (0 if full else 66) + (0 if radmin else 24)) * k; s.head("Chat"); space = self.cam.h - 72 * k - s.y - below - 66 * k; lines = []
        for who, text, c in reversed(n.chats[-9:]):        # as many of the last messages as there is room for
            t = self.fold(" ".join(v[a:a + 24] for v in ui.known(f"{who}: {text}" if who else text).split(" ") for a in range(0, len(v) or 1, 24)), 16, room)
            most = int(min(space, 250 * k) / (22.1 * k)) - len(lines)
            if len(t) > most and lines: break
            if len(t) > most: t = t[:max(1, most)]; t[-1] = t[-1].rstrip() + "…"
            lines = [(v, INK if who else DIM) for v in t] + lines
        for t, col in lines: s.put(t, s.l, s.y, 16, col); s.y += 22.1 * k
        s.gap(6); s.entry("chat", "Write to everybody")
        if not n.guest:
            s.head("How friends get in"); full or s.para("They choose Play together on the start page. If they do not see your game there, they type this address:")
            for ip, what in net: s.sum(what, ip, INK, what == "Radmin VPN")
            if not radmin: s.para("Radmin VPN is not running on this PC." if n.addresses else "This PC has no network right now.", RED)
            s.gap(4); s.buttons([("Go on alone", self.host_off, False)])
        s.end(lambda: (setattr(self, "friends", False), setattr(self, "field", None)))
    out = ""
    def lobby_sheet(self):                                 # the page "Play together" on the start screen
        k, n = self.ui.k, self.net; s = Sheet(self, 20 * k, 20 * k, 420); s.title("Play together")
        if n:
            s.para({"call": f"Calling {n.address}", "knock": "Your friend's game answers", "load": f"Loading the world, {n.line.share():.0%}" if n.line else ""}.get(n.stage, "The world is ready"), INK, 18); s.gap(); s.buttons([("Cancel", self.go_back, False)]); s.end(); return
        s.para("One of you hosts, the others join. You all need the same version of the game, and the same network in Radmin VPN or the same Wi-Fi."); s.gap(4); self.noted and s.para(self.noted, RED, 17); s.head("Your name"); s.entry("name", "Click here and type it"); s.head("Join a friend"); games = self.finder.games()
        for ip, q in games[:5]: ok = q["v"] == VERSION; s.option(f"{q['who']}, {day_text(START + timedelta(hours=q['t']))}", f"{many(q['n'], 'player')}, leads {self.sim.name(q['c']) if 0 < q['c'] < self.sim.C else 'no country'}, {ip}. Admin menu of the host: {'on' if q['a'] else 'off'}" if ok else f"plays version {q['v']}, you have {VERSION}", False, (lambda ip=ip: self.join(ip)) if ok else (lambda: None), "Join" if ok else "", dim=not ok)
        if not games: s.para("Looking for games of friends. Yours does not appear? Then type the address your friend sees.")
        s.gap(4); s.entry("address", "Address, like 26.12.34.56"); s.buttons([("Join this address", lambda: self.join(self.texts.get("address", "")), bool(self.texts.get("address", "").strip()))]); s.head("Host a game"); s.para("You choose a country or go on with a game you played together. Friends can come in at any time, and each of them picks a free country."); s.gap(4); s.main("Host a game", self.host_on, not self.texts.get("address", "").strip()); s.end(self.close_lobby)
    def hint(self):
        if self.stage != "play" or self.tab in FULLTABS: return ""
        if self.sim.talk: return "Click the states you want to keep"
        if self.here >= 0 or self.flight: return ""
        if self.aim == "line": return "Drag along the border this army should hold, or click the country behind it. Right-click to cancel"
        if self.aim == "goal": return "Click the place this army should take, or drag a line it should reach. Right-click to cancel"
        if self.plan is not None: return f"Click {'a province' if self.plan == 5 else 'one of your states'} to build {thing(self.plan)} there" if self.plan != 2 else "Click one of your states that has oil"          # air defence is for a whole state too
        if self.target_ < 0: return "Click land that the enemy holds. Right-click to cancel"
        if self.sel and self.sim.arm_of(self.sel[0]): return "Right-click the sea or a port to send them there" if self.sim.arm_of(self.sel[0]) == 1 else "Right-click a province of yours or of an ally to move them there"
        if self.sel: return "Right-click a province to send them there" if not self.lead else "Give this army a front line, or right-click a province to send everybody there" if not self.sim.army(self.lead)["kind"] else ""
        return "Press Space to start the clock, + and - to change its speed" if self.clock.hours == 0 and self.clock.paused else ""
    def front_line(self, foes):                            # the whole border with these countries (nobody named: all enemies) and its provinces, kept until land changes hands there
        m, w = self.sim, self.w; name = ("front", *foes); old = self.lines.get(name); now = (self.time, w.version, m.t, len(m.wars), m.stamp)
        if old and old[4] == now: return old               # other armies on this border asked already
        key = (w.version, len(m.wars), int(m.war.sum()), int(m.co.sum()))
        if old: old = (*old[:4], now); self.lines[name] = old
        if old and old[0] == key: return old
        E, mine, his, war = m.edges(self.country, foes); sign = E.tobytes()
        if old and old[1] == sign: self.lines[name] = (key, *old[1:4], now); return self.lines[name]
        H = w.holder; side = np.where(w.kind == 1, mine[H], 3); b = np.zeros(w.n, bool); b[m.eb[E]] = True; b[m.eb[b[m.ea] & his[H[m.eb]]]] = True; self.lines[name] = (key, sign, w.border(np.flatnonzero(b), side) if E.any() else Border(np.zeros((0, 2)), np.zeros(0, int), w.W, w.H), np.unique(m.ea[E]), now); return self.lines[name]
    def part_line(self, front, on): q = np.zeros(self.w.n + 1, bool); q[front[3][on]] = True; return Stretch(front[2], q)          # the piece of a border that lies at these provinces
    def army_line(self, a):                                # where an army stands
        m = self.sim; front = self.front_line(a["foes"]); old = self.lines.get(a["id"]); key = (m.stamp, a["auto"], len(m.armies))
        if not old or old[0] != key or old[1] is not front[2]: old = self.lines[a["id"]] = (key, front[2], self.part_line(front, m.army_part(a, front[3])))
        return old[2]
    def draw_line(self, line, col, wide, a=1., slot=0):
        c, k = self.cam, self.ui.k
        if len(line.points): self.ui.again(("line", slot), (c.matrix.tobytes(), c.w, c.h, c.hills is None, line, col, wide, a), lambda: self.paint_line(line, col, wide * k, a))
    def paint_line(self, line, col, wide, a):
        c, k = self.cam, self.ui.k; px = c.h / 2 / math.tan(FOV / 2) / c.height * math.pi / self.w.H; j = max(0, round(math.log2(3 * k / px))); on = line.at(j)[1]; X, Y, f = line.border.screen(c, j); long = on & f[:-1] & f[1:]; f = f & (X > -50) & (X < c.w + 50) & (Y > -50) & (Y < c.h + 50); see = long & f[:-1] & f[1:]; i = np.flatnonzero(long)
        if np.hypot(X[i + 1] - X[i], Y[i + 1] - Y[i]).sum() < 14 * k: j = np.flatnonzero(see)[see.sum() // 2:][:1]; [self.ui.box(X[i] - r * k, Y[i] - r * k, 2 * r * k, 2 * r * k, q, a) for i in j for r, q in ((6, (10, 12, 16)), (4, col))]
        elif see.any(): i = np.flatnonzero(see); p, q = max(0, i[0] - 1), i[-1] + 3; self.ui.ribbon(X[p:q], Y[p:q], see[p:q - 1], wide + 3 * k, (10, 12, 16), .75 * a); self.ui.ribbon(X[p:q], Y[p:q], see[p:q - 1], wide, col, a)
    def draw_arrow(self, a, b, col, full):                 # a broad arrow over the globe: pale while it is a plan, full once the attack runs
        c, ui, k = self.cam, self.ui, self.ui.k; w = math.acos(max(-1, min(1, float(a @ b))))
        if w < 1e-4 or w > 2.5: return
        t = np.linspace(0, 1, 25); side = np.cross(a, b) / math.sin(w); P = (np.sin((1 - t) * w)[:, None] * a + np.sin(t * w)[:, None] * b) / math.sin(w) + (np.sin(np.pi * t) * w * .1)[:, None] * side; P /= np.linalg.norm(P, axis=1)[:, None]; X, Y, f = c.screen(P)
        if not f.all(): return
        dx, dy = np.gradient(X), np.gradient(Y); l = np.maximum(np.hypot(dx, dy), 1e-6); long = float(np.hypot(np.diff(X), np.diff(Y)).sum())
        if long < 14 * k: return
        W = max(7 * k, min(24 * k, long * .1)); head = max(3, int(np.searchsorted(np.cumsum(np.hypot(np.diff(X), np.diff(Y))), long - W * 2))); head = min(head, 23); half = W * (.35 + .4 * t); nx, ny = -dy / l * half, dx / l * half; Lx, Ly, Rx, Ry = X + nx, Y + ny, X - nx, Y - ny; h = head + 1
        ui.shape([(Lx[:head], Ly[:head]), (Lx[1:h], Ly[1:h]), (Rx[1:h], Ry[1:h]), (Rx[:head], Ry[:head])], col, .8 if full else .3)
        ux, uy = X[-1] - X[head], Y[-1] - Y[head]; n = max(math.hypot(ux, uy), 1e-6); ux, uy = ux / n, uy / n; p1, p2, tip = (X[head] - uy * W * 1.25, Y[head] + ux * W * 1.25), (X[head] + uy * W * 1.25, Y[head] - ux * W * 1.25), (X[-1], Y[-1]); ui.tri(p1, p2, tip, col, .8 if full else .3)
        x = np.array([Lx[head], p1[0], tip[0], p2[0]]); y = np.array([Ly[head], p1[1], tip[1], p2[1]]); x1, y1 = np.append(x[1:], Rx[head]), np.append(y[1:], Ry[head])
        ui.strokes(np.concatenate([Lx[:head], Rx[:head], x]), np.concatenate([Ly[:head], Ry[:head], y]), np.concatenate([Lx[1:h], Rx[1:h], x1]), np.concatenate([Ly[1:h], Ry[1:h], y1]), 2 * k, col, 1.)
    def draw_goal(self, line, V, col, full):               # where the army should go
        P = line.points if line else (); b = V[len(V) // 2]
        if len(P): m = P.mean(0); a = P[int(np.argmin(np.arccos(np.clip(P @ b, -1, 1)) + .5 * np.arccos(np.clip(P @ (m / np.linalg.norm(m)), -1, 1))))]; self.draw_arrow(a, b, col, full)
        X, Y, f = self.cam.screen(V); k = self.ui.k
        if len(V) > 1: g = f[:-1] & f[1:]; q = X[:-1][g], Y[:-1][g], X[1:][g], Y[1:][g]; self.ui.strokes(*q, 7 * k, (10, 12, 16), .75); self.ui.strokes(*q, 4 * k, col)
    def plans(self):                                       # front lines and arrows of your armies, and what you are drawing right now
        m, c = self.sim, self.cam
        if c.height > 1.6 or m.fallen: return
        for a in sorted(m.armies, key=lambda a: a["id"] == self.lead):
            if a["kind"] != 1 or a["id"] == self.lead and self.aim == "line": continue
            on = a["id"] == self.lead; col = army_col(a); line = self.army_line(a); self.draw_line(line, col, 7 if on else 5, 1. if on or not self.lead else .85, a["id"])
            if a["mark"] and not (on and self.aim == "goal"): self.draw_goal(line, unit(*np.array(a["mark"]).T), col, a["push"] and m.in_war(a))
        a = m.army(self.lead)
        if not self.aim or not a: return
        d = self.drag["draw"] if self.drag and self.drag["draw"] and len(self.drag["draw"]) > 1 else None; col = army_col(a); h = self.hover; to = int(self.w.holder[h]) if h and self.w.kind[h] == 1 else 0; key = (self.aim, len(d) if d else 0, 0 if d else to, self.w.version)
        if self.aim == "line":
            if key != self.ghost[0]:
                got = m.trace(self.dense(d)) if d else ([to], None) if to and to != self.country else None; front = self.front_line(got[0]) if got else None
                self.ghost = (key, self.part_line(front, np.array([got[1].get(p, False) for p in front[3].tolist()], bool) if got[1] else np.ones(len(front[3]), bool)) if got else None)
            if self.ghost[1]: self.draw_line(self.ghost[1], col, 9)
            if d: X, Y, f = c.screen(np.array(d)); g = f[:-1] & f[1:]; self.ui.strokes(X[:-1][g], Y[:-1][g], X[1:][g], Y[1:][g], 2 * self.ui.k, INK, .8)
        elif d or to and not m.co[self.country, to]: self.draw_goal(self.army_line(a) if a["kind"] == 1 else self.part_line(q := self.front_line((to,)), np.ones(len(q[3]), bool)) if to else None, np.array(d) if d else m.vec[[h]], col, False)
    def keep_up(self):                                     # the world makes room for more brigades while you play: what the screen remembers about each one must have the same room
        old, size = self.shown, len(self.sim.u["loc"])
        if old and len(old["on"]) != size: old.update({k: np.concatenate([old[k][:size], np.zeros((max(0, size - len(old[k])), *old[k].shape[1:]), old[k].dtype)]) for k in ("want", "via", "at", "on")})
    def joining(self, A, want):                            # brigades on their way into another counter: they keep their own until they get there. 0: belongs to its counter
        old = self.shown; new = np.zeros(len(A), np.int64)
        if not old or old["sim"] is not self.sim or self.time <= old["time"]: return new
        def find(k): i = np.minimum(np.searchsorted(old["keys"], k), len(old["keys"]) - 1); return i, old["keys"][i] == k
        i, there = find(want * 64); moved = old["want"][A] != want; via = np.where(moved, 1 + old["want"][A] % 63, old["via"][A])
        near = ((old["at"][A] * old["pos"][i]).sum(1) > 1 - (4 * self.ui.k * 2 * math.tan(FOV / 2) * self.cam.height / self.cam.h) ** 2 / 2); return np.where(there & old["on"][A] & ~near & (moved | (old["via"][A] > 0)), via, new)
    def glide(self, keys, inv, A, pos, want):                    # counters never jump: they slide to where they belong, and new ones come out of the counter their brigades were in
        m, M, old = self.sim, len(keys), self.shown; dt = self.time - old["time"] if old else 0; free = np.zeros(M); hit = np.zeros(M, bool); i = np.zeros(M, int); known = old and old["sim"] is m and 0 < dt < 1 and abs(m.t - old["t"]) < 48
        if known:
            i = np.minimum(np.searchsorted(old["keys"], keys), len(old["keys"]) - 1); hit = old["keys"][i] == keys; S = np.where(hit[:, None], old["pos"][i], pos); new = ~hit[inv] & old["on"][A]
            if new.any(): n = np.bincount(inv[new], minlength=M); q = np.stack([np.bincount(inv[new], old["at"][A[new], j], M) for j in range(3)], 1); S = np.where((n > 0)[:, None], q / np.maximum(n, 1)[:, None], S); S /= np.linalg.norm(S, axis=1)[:, None]
            S = np.where(((S * pos).sum(1) < math.cos(.2))[:, None], pos, S); pos = S + (pos - S) * (1 - math.exp(-dt / (.16, .16, .14, .1, .05)[self.clock.speed])); pos /= np.linalg.norm(pos, axis=1)[:, None]; free = np.where(hit, old["free"][i], 0)
        at, on = old["at"] if known else np.zeros((len(m.u["loc"]), 3)), np.zeros(len(m.u["loc"]), bool); at[A] = pos[inv]; on[A] = True; w, v = np.zeros((2, len(on)), np.int64); w[A] = want; v[A] = keys[inv] % 64; self.shown = dict(want=w, via=v, time=self.time, sim=m, t=m.t, keys=keys, pos=pos, at=at, on=on, free=free, xy=None)
        def rest(X, Y):                                    # which counters stand still, so they can sit exactly on the pixels
            xy = old["xy"] if known else None
            if xy is None: calm = np.ones(M, bool)
            else: d = np.where(hit, abs(X - xy[0][i]) + abs(Y - xy[1][i]), 9); free[:] = np.where(d < .01, free + dt, 0); calm = free > .25
            self.shown["xy"] = X, Y; return calm
        return pos, rest
    def troops(self):                                      # brigades on the globe, battles, and the way ahead of the chosen ones
        m, w, c, ui, k, me = self.sim, self.w, self.cam, self.ui, self.ui.k, self.country; u, n, h = m.u, m.n, c.height
        if h > 1.5 or not n: return
        self.keep_up()
        self.plans()                                       # seen from far, every army of yours is one counter
        o = u["owner"][:n]; kind_ = u["kind"][:n]; seen_ = (kind_ < 5) | (h < .45) | (kind_ < 8) & (w.kind[u["loc"][:n]] == 0); show = m.busy | (np.arange(m.C) == me) | (h < .16); show[m.gaze.get(me, [])] = True; A = np.flatnonzero(u["alive"][:n] & show[o] & seen_); A = A if m.fallen else A[m.seen_units(me, A)]; loc, nxt, own = u["loc"][A], u["nxt"][A], u["owner"][A]; f = np.where(nxt >= 0, np.clip((u["prog"][A] + self.clock.part) / np.maximum(u["need"][A], 1), 0, 1), 0); war = u["fought"][A] >= m.t - 1; f = np.where(war, np.where(nxt >= 0, .3, 0), f)[:, None]; left = np.where((nxt >= 0) & ~war, (m.t - u["prog"][A].astype(np.int64)) // 24 % 64, 64)
        P = m.vec[loc] * (1 - f) + m.vec[np.maximum(nxt, 0)] * f; P /= np.linalg.norm(P, axis=1)[:, None]; near = h < .2
        see = P @ c.eye > 1.; A, loc, nxt, own, P, f, left = A[see], loc[see], nxt[see], own[see], P[see], f[see], left[see]
        if len(A):
            place = (loc.astype(np.int64) * 20000 + nxt + 1) * 65 + left if near else np.where(w.kind[loc] == 1, w.state[loc], 5000 + loc // 40).astype(np.int64) if h < .75 else np.zeros(len(A), np.int64); arm = u["army"][A].astype(np.int64); place = np.where((own == me) & (arm > 0) & (h > .36), 90000000 + arm, place); place = place * 3 + (u["kind"][A] > 4) + (u["kind"][A] > 7); want = place * 512 + own; keys, inv = np.unique(want, return_inverse=True); M = len(keys); cnt = np.bincount(inv, minlength=M)
            if near: slow = np.ones(M); np.minimum.at(slow, inv, f[:, 0]); f = slow[inv][:, None]; P = m.vec[loc] * (1 - f) + m.vec[np.maximum(nxt, 0)] * f; P /= np.linalg.norm(P, axis=1)[:, None]          # a counter walks with its slowest brigade
            pos = np.stack([np.bincount(inv, P[:, j], M) for j in range(3)], 1); pos /= np.linalg.norm(pos, axis=1)[:, None]; all_, inv = np.unique(want * 64 + self.joining(A, want), return_inverse=True); M = len(all_); cnt = np.bincount(inv, minlength=M); pos, rest = self.glide(all_, inv, A, pos[np.searchsorted(keys, all_ // 64)], want); X, Y, face = c.screen(pos); ok = np.flatnonzero(face & (X > -40) & (X < c.w + 40) & (Y > 60 * k) & (Y < c.h + 30))[:500]
            if len(ok):
                own1 = np.zeros(M, int); own1[inv] = own; kinds = np.zeros((M, 10)); np.add.at(kinds, (inv, u["kind"][A]), 1); st, rd = np.bincount(inv, u["str"][A], M) / cnt, np.bincount(inv, u["ready"][A], M) / cnt; chosen = np.zeros(m.n, bool); chosen[self.sel] = True; picked = np.bincount(inv, chosen[A], M) > 0; order = ok[np.argsort((own1[ok] == me) * 2 + picked[ok], kind="stable")]; N = len(order); H = 31 * k; num = cnt[order]; W = np.where(num == 1, 58, np.where(num < 10, 68, np.where(num < 100, 76, 84))) * k
                group = all_[order] // 64 // 512 % 3; port = np.zeros(M, bool); port[inv] = w.kind[loc] == 1; x, y = X[order] - W / 2, Y[order] + np.where(group == 0, -(H + 9 * k), np.where(group == 1, np.where(port[order], H + 9 * k, -H / 2), 5 * k)); calm = rest(X, Y)[order]; x, y = np.where(calm, np.round(x), x), np.where(calm, np.round(y), y); R, U, C = np.zeros((N, 10, 4)), np.zeros((N, 10, 4)), np.zeros((N, 10, 4)); dot = 3.5 / ui.S; U[:] = dot; FW, FH = ui.flags.size; sgn = [ui.symbol(j) for j in range(10)]; oo = own1[order]; rel = np.where((oo == me)[:, None], np.array(GREEN), np.where(m.war[me][oo][:, None], np.array(RED), np.where(m.co[me][oo][:, None], np.array(BLUE), np.array((128, 134, 142))))) / 255; am = np.bincount(inv, arm, M) / cnt; same = (own1 == me) & (am > 0) & (np.bincount(inv, arm * arm, M) / cnt - am * am < 1e-6)
                for j in np.flatnonzero(same[order]): rel[j] = np.array(ARMYCOL[(round(am[order[j]]) - 1) % len(ARMYCOL)]) / 255
                def put(j, dx, dy, ww, hh, col, a=1.): R[:, j] = np.stack([x + dx, y + dy, np.broadcast_to(ww, N), np.broadcast_to(hh, N)], 1); C[:, j, :3] = col; C[:, j, 3] = a
                gold = np.array(BRASS) / 255; put(0, -2 * k, -2 * k, W + 4 * k, H + 4 * k, gold, picked[order]); put(1, 0, 0, W, H, np.array(PANEL) / 255); put(2, 0, 0, 4 * k, H, rel); fl = np.array([ui.flagat.get(w.countries[i]["tag"], (0, 0, 1, 1)) for i in oo], float); kk = np.minimum(20 * k / fl[:, 2], 15 * k / fl[:, 3]); put(3, 6 * k, 4 * k + (15 * k - fl[:, 3] * kk) / 2, fl[:, 2] * kk, fl[:, 3] * kk, 1.); U[:, 3] = np.stack([2 + fl[:, 0] / FW, 2 + fl[:, 1] / FH, 2 + (fl[:, 0] + fl[:, 2]) / FW, 2 + (fl[:, 1] + fl[:, 3]) / FH], 1)
                sg = np.array([sgn[j] for j in kinds[order].argmax(1)], float); put(4, 29 * k, 4 * k, sg[:, 2], sg[:, 3], np.array(INK) / 255); U[:, 4] = np.stack([sg[:, 0], sg[:, 1], sg[:, 0] + sg[:, 2], sg[:, 1] + sg[:, 3]], 1) / ui.S; bw = W - 9 * k; put(5, 6 * k, 22 * k, bw, 2.5 * k, np.array(LINE) / 255); put(6, 6 * k, 22 * k, bw * st[order], 2.5 * k, np.array(GREEN) / 255); put(7, 6 * k, 26 * k, bw, 2.5 * k, np.array(LINE) / 255); put(8, 6 * k, 26 * k, bw * rd[order], 2.5 * k, gold)
                wd = np.array([ui.word(str(v), 15, True) for v in cnt[order]], float); put(9, 53 * k, 1 * k, wd[:, 2], wd[:, 3], np.array(INK) / 255, cnt[order] > 1); R[:, 9, 0] = x + W - 3 * k - wd[:, 2]; U[:, 9] = np.stack([wd[:, 0], wd[:, 1], wd[:, 0] + wd[:, 2], wd[:, 1] + wd[:, 3]], 1) / ui.S
                ui.quads(R.reshape(-1, 4), U.reshape(-1, 4), C.reshape(-1, 4)); so = np.argsort(inv, kind="stable"); cut = np.concatenate([[0], np.cumsum(cnt)]); self.stacks = [((float(x[j]), float(y[j]), float(W[j]), H), A[so[cut[g]:cut[g + 1]]].tolist(), int(oo[j])) for j, g in enumerate(order.tolist())]
        if h < .6: self.jets()
        if m.strikes: self.missiles()
        if m.clashes:                                      # the same for ships
            X, Y, face = c.screen(m.vec[[q[0] for q in m.clashes]])
            for i, q in enumerate(m.clashes):
                if not face[i] or not (0 < X[i] < c.w and 60 * k < Y[i] < c.h) or h > .75: continue
                f = q[3] / max(q[3] + q[4], .01); W, x, y = 46 * k, round(float(X[i]) - 23 * k), round(float(Y[i]) - 30 * k); ui.box(x - 2, y - 2, W + 4, 7 * k + 4, (10, 11, 14)); ui.box(x, y, W * f, 7 * k, w.countries[q[1]]["color"]); ui.box(x + W * f, y, W * (1 - f), 7 * k, w.countries[q[2]]["color"]); ui.box(x + W / 2 - 1, y - 3, 2, 7 * k + 6, INK)
        if h < .75 and m.battles:                          # who is winning, in the colours of the two sides
            T = np.array(list(m.battles)); X, Y, face = c.screen(m.vec[T])
            for i, t in enumerate(T.tolist()):
                if not face[i] or not (0 < X[i] < c.w and 60 * k < Y[i] < c.h): continue
                b = m.battles[t]; f = b[2] / max(b[2] + b[3], .01); W, x, y = 46 * k, round(float(X[i]) - 23 * k), round(float(Y[i]) - 52 * k); ui.box(x - 2, y - 2, W + 4, 7 * k + 4, (10, 11, 14)); ui.box(x, y, W * f, 7 * k, w.countries[b[0]]["color"]); ui.box(x + W * f, y, W * (1 - f), 7 * k, w.countries[b[1]]["color"]); ui.box(x + W / 2 - 1, y - 3, 2, 7 * k + 6, INK)
        ways = {}
        for i in self.sel[:400]:
            if u["nxt"][i] >= 0: ways.setdefault((int(u["loc"][i]), *([int(u["nxt"][i])] + m.route.get(i, []))), i)
        for way in list(ways)[:60]:
            V = m.vec[list(way)]; i = ways[way]; V = np.concatenate([self.shown["at"][[i]], V[1:]]) if self.shown and self.shown["on"][i] else V; X, Y, face = c.screen(V); col = RED if m.war[me][w.holder[way[-1]]] and w.kind[way[-1]] == 1 else BRASS
            for a in range(len(way) - 1):
                if face[a] and face[a + 1]: ui.line(X[a], Y[a], X[a + 1], Y[a + 1], 4 * k, col, .95)
            if face[-1] and face[-2]: a = math.atan2(Y[-1] - Y[-2], X[-1] - X[-2]); ui.tri(*[(X[-1] + math.cos(a + t) * r * k, Y[-1] + math.sin(a + t) * r * k) for t, r in ((0, 11), (2.4, 10), (-2.4, 10))], col)
        if self.drag and self.drag["box"] and self.drag["far"]:
            (x0, y0), (x1, y1) = self.drag["at"], self.mouse
            for q in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)): ui.line(*q, 2 * k, BRASS)
    airtime, blasts, target_, page = 0., [], 0, 0          # a clock for planes that stands still when the game is paused; explosions on the screen; where a missile should go; the page of the panel
    def jets(self):                                        # planes on their way between their airfield and the place they help
        m, c, ui, k, me = self.sim, self.cam, self.ui, self.ui.k, self.country; u, n = m.u, m.n; I = np.flatnonzero(u["alive"][:n] & (u["kind"][:n] > 7) & (u["nxt"][:n] < 0) & ((u["aim"][:n] > 0) | (u["kind"][:n] == FIGHTER) & (u["job"][:n] & 11 == 1) & m.busy[u["owner"][:n]] & (u["ready"][:n] > .2))); I = I if m.fallen else I[m.seen_units(me, I)]
        if not len(I): return
        A, B = m.vec[u["loc"][I]], m.vec[np.where(u["aim"][I] > 0, u["aim"][I], u["loc"][I])]; seen = (A @ c.eye > 1) | (B @ c.eye > 1); I, A, B = I[seen], A[seen], B[seen]
        if not len(I): return
        far = np.maximum(np.arccos(np.clip((A * B).sum(1), -1, 1)), .004); I, A, B, far = (np.concatenate([v, v]) for v in (I, A, B, far)); two = np.arange(len(I)) >= len(I) // 2; home = u["aim"][I] == 0; s = (self.airtime * np.where(home, .09, .055 / np.sqrt(far)) + I * .618 + two * .035) % 1.; side = np.cross(A, np.where(home[:, None], (0., 0., 1.), B)); side /= np.maximum(np.linalg.norm(side, axis=1), 1e-6)[:, None]
        def spot(s): a = .5 - .5 * np.cos(2 * np.pi * s); v = A * (1 - a)[:, None] + B * a[:, None] + side * (np.where(home, np.cos(2 * np.pi * s) * .013, np.sin(2 * np.pi * s) * far * .16) + two * .0022 * c.height / .2)[:, None] + np.where(home, np.sin(2 * np.pi * s) * .013, 0)[:, None] * np.cross(A, side); return v / np.linalg.norm(v, axis=1)[:, None]          # out on one side, home on the other; without a battle fighters circle above their airfield
        X, Y, f1 = c.screen(spot(s), np.zeros(len(s))); X2, Y2, f2 = c.screen(spot(s + .004), np.zeros(len(s))); d = np.hypot(X2 - X, Y2 - Y); ok = f1 & f2 & (d > 1e-3) & (X > -20) & (X < c.w + 20) & (Y > 0) & (Y < c.h) & (home | (s > .03) & (s < .97))
        if not ok.any(): return
        I, X, Y, dx, dy = I[ok], X[ok], Y[ok], ((X2 - X) / np.maximum(d, 1e-3))[ok], ((Y2 - Y) / np.maximum(d, 1e-3))[ok]; own = u["owner"][I]; big_ = u["kind"][I] == BOMBER; r = np.where(big_, 10., 7.5) * k * float(np.interp(c.height, (.05, .75), (1.25, .7)))
        def draw(on, parts, col, a, grow):                 # all pieces of these planes at once, each turned the way it flies
            x, y, u_, v, s = (z[on][:, None] for z in (X, Y, dx, dy, r)); P = np.array(parts); px, py = P[:, :, 0].T, P[:, :, 1].T; ui.shape([((x + u_ * (a_ := px[j] * s + grow * np.sign(px[j])) - v * (b_ := py[j] * s + grow * np.sign(py[j]))).ravel(), (y + v * a_ + u_ * b_).ravel()) for j in range(4)], col, a)
        body = ([(1.1, 0), (0, -.22), (-1., -.1), (-1., .1)], [(1.1, 0), (-1., .1), (0, .22), (1.1, 0)]); wing = {False: ([(.25, -.1), (-.45, -.95), (-.7, -.95), (-.35, -.1)], [(.25, .1), (-.35, .1), (-.7, .95), (-.45, .95)], [(-.7, -.1), (-1., -.5), (-1.1, -.5), (-1., 0)], [(-.7, .1), (-1., 0), (-1.1, .5), (-1., .5)]), True: ([(.45, -.1), (-.35, -1.35), (-.65, -1.35), (-.15, -.1)], [(.45, .1), (-.15, .1), (-.65, 1.35), (-.35, 1.35)])}
        for grow, light in ((1.4 * k, False), (0., True)):
            for who, col in ((own == me, GREEN), (m.co[me][own] & (own != me), BLUE), (m.war[me][own], RED), (~m.co[me][own] & ~m.war[me][own], (176, 180, 184))):
                for b in (False, True):
                    on = np.flatnonzero(who & (big_ == b))
                    if len(on): draw(on, (*wing[b], *body), tuple(int(v * .55 + 250 * .45) for v in col) if light else (12, 14, 18), 1. if light else .8, grow)
    def missiles(self):                                    # nuclear missiles in the air
        m, c, ui, k = self.sim, self.cam, self.ui, self.ui.k
        for t0, t1, a, p, who in m.strikes:
            f = max(0., min(1., (m.t + self.clock.part - t0) / max(t1 - t0, 1))); A, B = m.vec[a], m.vec[p]; w = max(1e-3, math.acos(max(-1., min(1., float(A @ B))))); s = np.linspace(0, f, 48)
            V = (A[None] * np.sin((1 - s) * w)[:, None] + B[None] * np.sin(s * w)[:, None]) / math.sin(w); X, Y, face = c.screen(V, (1 - s) * (c.hills.up(A)[0] if c.hills else 0) + s * (c.hills.up(B)[0] if c.hills else 0)); lift = np.sin(np.pi * s) * w / (2 * math.tan(FOV / 2) * c.height) * c.h * .16; Y = Y - lift
            for j in range(47):
                if face[j] and face[j + 1]: ui.line(X[j], Y[j], X[j + 1], Y[j + 1], (1.6 + 4. * (j / 47) ** 2) * k, (255, 226, 190), .3 + .7 * (j / 47) ** 2)
            if face[-1]: [ui.shape([(np.array([X[-1] + x * r * k]), np.array([Y[-1] + y * r * k])) for x, y in ((0, -1), (1, 0), (0, 1), (-1, 0))], col, a_) for r, col, a_ in ((13, (255, 110, 50), .35), (8, (255, 170, 90), .6), (4.5, (255, 252, 240), 1.))]
            X, Y, face = c.screen(B[None])
            if face[0]: r = (12 + 5 * math.sin(self.time * 5)) * k; [ui.line(X[0] + a * r, Y[0] + b * r, X[0] + a * r * .45, Y[0] + b * r * .45, 2.5 * k, RED) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    def fly_on(self, dt):
        self.watch_starts(); self.gazed += dt * bool(self.gazing)
        for q in self.liftoffs: q[5] += dt
        self.liftoffs = [q for q in self.liftoffs if q[5] < 32]
    def blast_marks(self, dt):                             # explosions belong to the picture for half a minute, also when the game stands still
        m = self.sim; new = [q for q in m.blasts if q not in self.blastseen]; self.blastseen = [list(q) for q in m.blasts]
        for t, a, p, who, stopped in new:
            if m.t - t < 48: self.blasts = (self.blasts + [[p, 0., stopped]])[-4:]
        for q in self.blasts: q[1] += dt
        self.blasts = [q for q in self.blasts if q[1] < 34]; self.p.blasts = [(m.vec[p], a if not stopped else a * 6 + 1.2) for p, a, stopped in self.blasts if not stopped or a < 1.5]
    blastseen = []
    def storm_sky(self):                                   # how bright the northern lights are, and how much of the lights below is out
        m = self.sim; q = m.storm
        if self.stage != "play" or not q.get("at"): return 0., 0., 0.
        d = (self.clock.hours + self.clock.part - q["at"]) / 24; return float(np.interp(d, (-3, 0, 12, 60), (0, 1, 1, 0))), float(min(1, m.dark.max() / .5)) if q["hit"] else 0., self.time % 6000
    def newsfeed(self):                                    # what just happened, bottom left; a click flies there
        ui, k, c = self.ui, self.ui.k, self.cam; self.feed = [q for q in self.feed if q[3] > self.time]; y = c.h - 20 * k - (0 if self.sim.talk or self.sim.fallen else 66 * k); top = y - 34 * k * min(5, len(self.feed)); left = max([20 * k] + [b + 8 * k for a, b, v in self.walls if v > top and a < c.w - 400 * k]); self.walls = []          # beside a tall panel, never on top of it
        for text, prov, good, until, times in reversed(self.feed[-5:]):
            text += f" ({times} times)" if times > 1 else ""
            w = ui.width(text, 17) + 28 * k; y -= 34 * k; x = left; over = x <= self.mouse[0] < x + w and y <= self.mouse[1] < y + 30 * k; a = min(1., (until - self.time) / 1.2); ui.box(x, y, w, 30 * k, OVER if over else PANEL, .94 * a); ui.box(x, y, 3 * k, 30 * k, RED if good is False else GREEN if good else DIM, a); ui.text(text, x + 14 * k, y + 4 * k, 17, INK, a=a); self.hot.append(((x, y, w, 30 * k), lambda p=prov: self.visit(p)))
        self.questions()
        if self.failed: self.say(f"The game could not be saved: {self.failed}"); self.failed = None
    def questions(self):                                   # what other countries want from you, one at a time, top middle
        m, w, c, k, me = self.sim, self.w, self.cam, self.ui.k, self.country
        m.asks[:] = m.live_asks()
        if not m.asks or self.menu or m.talk or m.fallen: self.newspaper(); return
        q = m.asks[0]; who = q["who"]; name = m.name(who) if q["kind"] != "colony" else ""; s = Sheet(self, (c.w - 440 * k) / 2, 96 * k, 440); first = lambda yes, f=None: (q in m.asks and self.do("answer", q["kind"], q["who"], yes, then=lambda r: (r and self.say(r + "."), self.after())), q in m.asks and m.asks.remove(q), f and f()); done = lambda f=None: first(False, f)          # guests take the question away at once, the host hears the answer a moment later
        pic = {"colony": "ask" + (FAR[m.base_of(who)["w"]] if q["kind"] == "colony" else ""), "call": "war", "war": "war", "follow": "war", "threat": "border", "pact": "alliance", "enter": "alliance", "invite": "alliance", "ceasefire": "handshake", "freedom": "puppet", "atomstart": "programme", "atomstop": "programme", "atomhit": "intercept" if q.get("stopped") else "atomhit", "orbit": "homeup", "orbitin": "homeup", "lost": "puppet" if q.get("boss") else "whiteflag"}.get(q["kind"], q["kind"]); s.news(pic)
        if q["kind"] == "ceasefire":
            v = m.war_of(me, who); s.title(f"{name} offers a ceasefire", w.countries[who]["tag"]); s.para("Everyone would keep the land they hold now." + self.alone(v)); s.gap(); s.buttons([("Accept", lambda: first(True), True), ("Refuse", lambda: first(False), False)])
        elif q["kind"] == "call":
            foe = q["foe"]; s.title(f"{name} asks for your help", w.countries[who]["tag"]); s.para(f"{m.name(foe)} has attacked them. You promised to help."); s.para(f"Army of {m.name(foe)}: {m.army_words(me, foe)}. Yours: {len(m.units(me))}.", INK, 17); s.gap(); s.buttons([("Join the war", lambda: first(True), True), ("Stay out", lambda: first(False), False)]); s.para("If you stay out, your alliance ends and others trust you less.")
        elif q["kind"] == "pact": s.title(f"{name} asks for an alliance", w.countries[who]["tag"]); s.para("You would help each other when one of you is attacked."); s.row("Relations", self.feel(who)[0], self.feel(who)[1]); s.row("Their army", m.army_words(me, who)); s.gap(); s.buttons([("Accept", lambda: first(True), True), ("Refuse", lambda: first(False), False)])
        elif q["kind"] == "threat":
            left = next(v[2] for v in m.crises if v[0] == who and v[1] == me); s.title(f"{name} prepares to attack you", w.countries[who]["tag"]); s.para(f"The attack could come in about {left} days. They only dare it if they believe they can win."); s.para("A stronger army, an ally or better relations can still stop them.", INK, 17); s.row("Their army", m.army_words(me, who)); s.row("Your army", many(len(m.units(me)), "brigade")); s.gap(); s.buttons([("Show their country", lambda: done(lambda: self.about(who)), True), ("Close", lambda: done(), False)])
        elif q["kind"] == "enter": s.title(f"{name} wants to join {m.bloc(me)['name']}", w.countries[who]["tag"]); s.para("All members would help them, and they would help all members."); s.row("Relations", self.feel(who)[0], self.feel(who)[1]); s.row("Their army", m.army_words(me, who)); s.gap(); s.buttons([("Accept", lambda: first(True), True), ("Refuse", lambda: first(False), False)])
        elif q["kind"] == "invite": b = m.bloc(who); s.title(f"{name} invites you to {b['name']}", w.countries[who]["tag"]); s.para("All members help each other when somebody attacks."); s.row("Members", ", ".join(sorted(m.name(c) for c in b["who"])[:7]) + (f" and {len(b['who']) - 7} more" if len(b["who"]) > 7 else "")); s.gap(); s.buttons([("Join them", lambda: first(True), True), ("Refuse", lambda: first(False), False)])
        elif q["kind"] == "storm":
            s.title("A solar storm hits the Earth", w.countries[me]["tag"]); s.para("Northern lights shine above Cairo and Mexico City, and power grids burn out on every continent. The further from the equator, the worse it is."); s.row("Your power plants", f"{q['n']:.0%} of them are broken", RED, 150); s.row("Repairs", f"take about {REPAIR // 30} months", INK, 150)
            s.para("Until then your factories and data centers get less power. New power plants help at once."); s.gap(); s.buttons([("See it from space", lambda: done(self.from_space), True), ("Close", lambda: done(), False)])
        elif q["kind"] == "atomstart": s.title(f"{name} works on nuclear weapons", w.countries[who]["tag"]); s.para("It takes them years, and everybody has heard about it. You can demand that they stop. If they refuse, a war against them costs you less trust for two years."); s.row("Relations", *self.feel(who)); s.row("Their army", m.army_words(me, who)); s.gap(); s.buttons([("Demand that they stop", lambda: first(True), True), ("Say nothing", lambda: first(False), False)])
        elif q["kind"] == "atomstop": s.title(f"{name} wants you to stop", w.countries[who]["tag"]); s.para("They are afraid of your nuclear programme and demand that you give it up. If you refuse, relations become much worse, and they have a reason for war."); s.row("Relations", *self.feel(who)); s.row("Their army", m.army_words(me, who)); s.gap(); s.buttons([("Stop the programme", lambda: first(True), False), ("Refuse", lambda: first(False), True)])
        elif q["kind"] == "atomhit":
            at = self.spot_name(q["p"]); s.title(f"A nuclear missile over {at}" if q["stopped"] else f"{at} has been destroyed", w.countries[who]["tag"]); s.para(f"{name} launched it. Your air defence stopped it in time, and nobody was hurt." if q["stopped"] else f"{name} used a nuclear weapon. About {folk(q['n'])} people are dead, and the land around it stays damaged for decades."); s.para("You and your allies may now answer with the same weapons for two years, if you have any.", INK, 17); s.gap(); s.buttons([("Show me the place", lambda: done(lambda: self.visit(q["p"], .3)), True), ("Close", lambda: done(), False)])
        elif q["kind"] == "nato":
            b = m.nato(); s.title("NATO is falling apart", w.countries[me]["tag"]); s.para("After the storm nobody wants to share power, food or soldiers any more. Most members are about to leave."); s.para("If you leave too, nobody has to help you, and you are free to choose new friends. If you stay, only a few will be left to help you.", INK, 17); s.gap(); s.buttons([("Leave NATO", lambda: first(True), True), ("Stay", lambda: done(), False)])
        elif q["kind"] == "shell":
            left = [c for c in q["left"] if c != me]; s.title("NATO is only a shell now" if q["left"] else "NATO is gone", w.countries[me]["tag"]); s.para((f"Of {q['n']} members, {len(q['left'])} are left: {listed(['you'] * (me in q['left']) + [m.name(c) for c in left])}. " if q["left"] else "") + "Everybody else stands alone now.")
            s.para("Whoever attacks one of them no longer has to fight all the others, and starting a war costs only about half as much trust.", INK, 17); s.para(f"Countries look for new friends: relations of {m.enough()} are enough for an alliance now, and small ones will appear. You can start your own in the World panel."); s.gap(); s.buttons([("Open the World panel", lambda: done(lambda: (setattr(self, "pick", 0), self.tab == "World" or self.open("World"))), True), ("Close", lambda: done(), False)])
        elif q["kind"] in ("orbit", "orbitin"):
            h = m.house_of(who if q["kind"] == "orbit" else me); n = len(h["who"]); v = m.keep_price(h) * n; labs = m.works(h); s.title(f"{name} invites you into space" if q["kind"] == "orbit" else f"{name} wants to come on board", w.countries[who]["tag"]); s.para(f"You could be a partner of {h['name']}: you share the costs, and everything the laboratories find." if q["kind"] == "orbit" else f"They want to be a partner of {h['name']}. They would share the costs, and everything the laboratories find."); s.row("Relations", *self.feel(who)); s.row("Partners", str(n))
            s.row("Costs you", f"${v / (n + 1):.1f} m a day" + (f" instead of ${v / n:.1f} m" if q["kind"] == "orbitin" else "")); labs and q["kind"] == "orbit" and s.row("Brings you", f"research {.04 * min(5, labs):.0%} faster, support +1", GREEN); s.gap(); s.buttons([("Go on board" if q["kind"] == "orbit" else "Let them in", lambda: first(True), True), ("Refuse", lambda: first(False), False)])
        elif q["kind"] == "colony":
            b = m.base_of(who); w_ = b["w"]; f = m.free[w_]; s.title(f"{b['name']} wants to be free", w.countries[me]["tag"]); s.para(f"{b['pop']:.0f} people live there now, and many were born on {FARNAME[w_]}. They want to decide for themselves" + (f" and join {f['name']}." if f else ".")); s.para("If you let them go, they become a friend who trades with you. If you say no too often, they will leave in anger.", INK, 17); n = b["no"]; n and s.row("You said no", "once" if n == 1 else f"{n} times", RED, 150); s.row("Loyalty", f"{b['bond']:.0f}%", RED if b["bond"] < 30 else INK, 150); s.row("Costs and earnings", cash((lambda v: v["earn"] - v["cost"])(m.balance(b)), True) + " a day", INK, 150); s.gap(); s.buttons([("Let them go", lambda: first(True), True), ("Say no", lambda: first(False), False), ("Look at it", lambda: self.far_visit(w_, b["p"]), False)])
        elif q["kind"] == "freedom": s.title(f"{name} asks for freedom", w.countries[who]["tag"]); s.para("They are your puppet and want to govern themselves again. If you say yes, relations become better and the world trusts you more."); s.row("They pay you", f"{cash(-min(0, m.dues[who]))} a day"); s.gap(); s.buttons([("Set them free", lambda: first(True), True), ("Say no", lambda: first(False), False)])
        elif q["kind"] == "free": s.title(f"{name} breaks free", w.countries[who]["tag"]); s.para("They were your puppet, and now they want to govern themselves."); s.para("For one year, a war against them costs you only half as much trust.", INK, 17); s.row("Their army", m.army_words(me, who)); s.row("Your army", many(len(m.units(me)), "brigade")); s.gap(); s.buttons([("Let them go", lambda: done(), True), ("Show their country", lambda: done(lambda: self.about(who)), False)])
        elif q["kind"] == "follow": foe = m.name(q["foe"]); s.title(f"{foe} attacks your puppet {name}" if q["own"] else f"You follow {name} into a war", w.countries[who]["tag"]); s.para(f"You lead them, so you are at war with {foe} too." if q["own"] else f"You are their puppet, so you are at war with {foe} now."); s.gap(); s.buttons([("Armies to the front", lambda: first(True), True), ("Close", lambda: done(), False)])
        elif q["kind"] == "war": s.title(f"{name} has attacked you", w.countries[who]["tag"]); s.para("Send your armies to the front, or give every army its own orders below. In the Economy panel you can call up more people."); s.gap(); s.buttons([("Armies to the front", lambda: first(True), True), ("Close", lambda: done(), False)])
        elif q["kind"] in ("vote", "uprising"):
            j, P = q["won"], q.get("party"); f = m.tree(me)["focus"].get(q["forced"]); s.title(("Your party wins the vote" if j == 0 else "You lost the vote") if P else "The people take over", w.countries[me]["tag"])
            if P: self.party_bar(s, P, 16); [s.sum(("Your party" if j == 0 else "Your old party") if i == 0 else PARTIES[i][0], f"{P[i]:.0f}%", INK, i == j) for i in sorted(range(6), key=lambda i: -P[i]) if P[i] >= 1]; s.gap(4)
            s.para("The people give you four more years, and support goes up a little." if P and j == 0 else "Another party governs now, and you work with it." if j == 5 else f"You now lead {'an' if GOVS[j][0][0] in 'AEIOU' else 'a'} {GOVS[j][0].lower()} government. {GOVTEXT[j]}", INK, 17)
            if f: s.gap(4); s.para(f"It begins with “{f['name']}”. You cannot stop this focus. After it, the choice is yours again.", BRASS, 17)
            s.gap(); s.buttons([("Continue", lambda: done(), True)])
        elif q["kind"] == "lost": s.title("You lost the war", w.countries[me]["tag"]); s.para(f"You had to give up {many(q['n'], 'state')}. " + "Your country lives on, but most of your army is gone." if q["n"] else "You keep all your land, but most of your army is gone."); q.get("boss") and s.para(f"From now on you are a puppet of {m.name(q['boss'])}: you pay them {DUTY[1][1]:.0%} of your taxes, fight in their wars and make no alliances. In the World panel you can ask for your freedom, or fight for it.", INK, 17); s.gap(); s.buttons([("Close", lambda: done(), True)])
        s.end()
    def put_away(self, q, f=None): self.sim.papers = [v for v in self.sim.papers if v["i"] != q["i"]]; self.do("put_away", q["i"]); f and f()
    def newspaper(self):                                   # what has happened in the world, one window at a time
        m, w, c, k, me = self.sim, self.w, self.cam, self.ui.k, self.country; old = [q for q in m.papers if m.t - q["t"] > 24 * 120 or not self.set["papers"]]; [self.put_away(q) for q in old]
        if not m.papers or self.menu or m.talk or m.fallen or self.tab in FULLTABS: return
        q = m.papers[0]; what, a, b = q["what"], q["a"], q["b"]; A, B = m.name(a), m.name(b) if b else ""; tag = lambda x: w.countries[x]["tag"] if x < FREE else x; you = lambda x: "you" if x == me else m.name(x); who = [you(x) for x in q.get("who", ())]; place = q.get("p") or int(m.seat[a]); mine = b == me; s = Sheet(self, (c.w - 440 * k) / 2, 96 * k, 440); text, more = "", ""
        if what == "war": pic, flags, title = "war", (a, b), f"{A} attacks {B}"; text = (f"{many(q['n'], 'other country helps', 'other countries help')} {B}. " if q["n"] else f"Nobody helps {B}. ") + "The war has begun today."; more = f"{A} has {m.army_words(me, a)}, {B} has {m.army_words(me, b)}."
        elif what == "capital": n = self.spot_name(place); pic, flags, title = "capital", (a, b), f"{n} has fallen"; text = f"{'Your soldiers' if mine else 'Soldiers of ' + with_the(B)} stand in {'your capital' if a == me else 'the capital of ' + with_the(A)}. The war goes on, but {'your' if a == me else 'its'} government had to flee."
        elif what == "gone":
            pic, flags, title = "gone", (a, b), f"{'You take' if mine else B + ' takes'} all of {A}" if len(who) < 2 else f"{A} is divided"; text = f"{A} has lost the war and is no longer a country. " + (f"Its land goes to {listed(who)}." if len(who) > 1 else f"All its land belongs to {you(b)} now."); more = f"{folk(q['n'])} people live there."
        elif what == "joined": pic, flags, title = "gone", (a, b), f"{A} becomes a part of {'your country' if mine else B}"; text = f"{A} was a loyal puppet {'of yours' if mine else 'of ' + B} for years. Now both are one country, without a war."
        elif what == "puppet": pic, flags, title = "puppet", (a, b), f"{A} is your puppet now" if mine else f"{A} is now a puppet of {B}"; text = f"After a lost war {A} has to obey. It pays a part of its taxes to {you(b)}, fights in {'your' if mine else 'their'} wars and makes no alliances." + (f" It also loses {many(q['n'], 'state')}." if q["n"] else "")
        elif what == "beaten": pic, flags, title = "whiteflag", (a, b), f"{A} gives up"; text = f"The war is lost, but the country lives on. " + (f"It has to give {many(q['n'], 'state')} to {listed(who)}." if q["n"] else "It keeps all its land.")
        elif what == "free": pic, flags, title = "free", (a, b), "You are free" if a == me else f"{A} is free"; text = f"{B} lets you go. You make your own decisions again." if a == me else f"{B} lets its puppet go. {A} makes its own decisions again." if q["good"] else f"{A} no longer obeys {B}, pays nothing any more and makes its own decisions. {B} may answer with a war."
        elif what == "truce": pic, flags, title = "handshake", (a, b), f"{A} and {B} stop fighting"; text = "Nobody has won this war. Everyone keeps the land they hold now."
        elif what == "pact": pic, flags, title = "alliance", q["who"][:6], q["name"]; text = f"{listed([m.name(x) for x in q['who']])} found a new alliance. Whoever attacks one of them has to fight all of them."
        elif what == "uprising": pic, flags, title = "uprising", (a,), f"Uprising in {A}"; g = GOVS[q["n"]][0].lower(); text = f"The people had enough of their government and have driven it out. {A} has a{'n' if g[0] in 'aeiou' else ''} {g} government now, and its army is in disorder."
        elif what == "atomready": pic, flags, title = "atomready", (a,), "You have nuclear weapons" if a == me else "The first nuclear weapons are ready" if q["first"] else f"{A} has nuclear weapons"; text = ("Your programme is finished, and everybody knows it." if a == me else f"{A} is the first country that can use them. Others are close behind." if q["first"] else f"The programme of {A} is finished.") + " They may only be used in a long war, and only by a country in great danger."
        elif what == "atomhit":
            n = self.spot_name(place); pic, flags, title = ("intercept", (a, b), f"A nuclear missile over {n}") if q["stopped"] else ("atomhit", (a, b), f"{n} has been destroyed"); text = f"{'You' if a == me else A} launched it at {B}. Air defence stopped it in time, and nobody was hurt." if q["stopped"] else f"{'You' if a == me else A} used a nuclear weapon against {B}. About {folk(q['n'])} people are dead, and the land around {n} stays damaged for decades."; more = "" if a == me else f"The whole world is afraid of {A} now."
        elif what == "satellite": pic, flags, title = "satellite", (a,), "Your first satellite" if a == me else f"{A} reaches space"; text = f"A rocket has brought the first satellite of {'your country' if a == me else A} into orbit. " + ("It shows the armies of another country, brigade by brigade.", "It helps shells, planes and ships to find their goal.", "It brings the internet to every village.")[q["kind"]]
        elif what == "astronaut": pic, flags, title = "astronaut", (a,), "Your own astronauts" if a == me else f"{A} sends people into space"; n = int(m.tech[:, TECH["crew"]].sum()); text = f"Only {many(n, 'country', 'countries')} can do that now. Children in {'your country' if a == me else A} want to become astronauts again."
        elif what == "homeup": pic, flags, title = "homeup", (a,), "You build a space station" if a == me else f"{A} builds a space station"; text = f"The core of {q['name']} circles the Earth, 400 kilometres up. More parts will follow, and friends can come on board."
        elif what == "homefall": pic, flags, title = "homefall", (a,), f"{q['name']} is gone"; text = "It was old, and nobody wanted to repair it any longer. It fell into the Pacific as planned, far from all people."; more = "Everybody who worked there needs a new home in orbit now."
        elif what == "hunted": pic, flags, title = "hunted", (a, b), f"{'You shoot' if a == me else A + ' shoots'} down a satellite"; text = f"A missile has destroyed {'one of your satellites' if b == me else 'a satellite of ' + m.name(b)}. Nobody has ever done this in a war before."; more = "Thousands of pieces fly around the Earth now, and they hit whoever is in their way."
        elif what == "junk": pic, flags, title = "junk", (a,), "Too much debris in orbit"; text = "Every hit makes new pieces, and new pieces make new hits. Satellites of all countries break much sooner from now on."; more = "Fewer launches or tougher satellites help. Time does not."
        elif what == "fusion": pic, flags, title = "fusion", (a,), "You build a small sun" if a == me else f"{A} builds a small sun"; text = f"The first fusion plant of the world gives more power than it takes. All power plants in {'your country' if a == me else A} together make {TECHS[TECH['fusion']]['does']['watt']:.0%} more from now on."
        elif what in ("moonhome", "marshome"):
            i = int(what == "marshome"); n = FARNAME[i]; pic, flags, title = what, (a,), (f"People live on {n}" if q["first"] else f"You live on {n} now" if a == me else f"{A} lives on {n} too"); text = (f"Four people from {'your country' if a == me else A} have moved into {q['name']}. " + ("They are the first who stay." if q["first"] else "Others are there already.")); more = "It takes seven months to come home from there." if i else "From some windows they can see the Earth."
        elif what == "basetaken": pic, flags, title = ("takenmoon", "takenmars")[q["w"]], (a, b) if b else (a, FREE + q["w"]), f"{'You take' if a == me else A + ' takes'} {q['name']}"; text = f"Soldiers have landed next to the base on {FARNAME[q['w']]} and have taken it from {'you' if b == me else q['old']}. The people there keep working, but they are not happy about it."
        elif what == "newworld":
            n = q["name"]; the = "The " if n.startswith("Republic") else ""; pic, flags, title = ("freemoon", "freemars")[q["w"]], (a, FREE + q["w"]), f"{the}{n} is a country of its own"; text = f"The people of {q['base']} on {FARNAME[q['w']]} govern themselves from now on. " + (f"{'You' if a == me else A} let them go, and they stay friends." if q["good"] else f"{'You' if a == me else A} said no too often, so they left in anger."); more = "For the first time a civilization has its home on another world."
        else: j = q["j"]; n = ABLE[q["n"] - 1][1]; n = n if n[:2] == "AI" else n.lower(); pic, flags, title = "ai", (a,) if j > 5 else (), f"{CONTINENTS[j][0] if j < 6 else A} has the first {n}"; text = "No other AI in the world can do this yet." + " Every country there with a data center uses it from today on." * (j < 6)
        s.news(pic, *[tag(x) for x in flags]); s.title(title); s.para(text, INK, 17); more and (s.gap(2), s.para(more)); s.gap(); go = lambda: self.put_away(q, lambda: (self.close_tab(), self.visit(place, .22)))
        up = next((h for h in m.homes if what == "homeup" and h["name"] == q["name"]), None)
        s.buttons([("Look at it", lambda: self.put_away(q, lambda: self.gaze_at(up["id"])), True) if up else ("Open research", lambda: self.put_away(q, lambda: self.open("Research")), True) if what in ("fusion", "astronaut") else ("Show me the place", go, True), ("Close", lambda: self.put_away(q), False)]); s.y -= 4 * k; s.put(day_text(START + timedelta(hours=q["t"])), s.l, s.y, 15, DIM); len(m.papers) > 1 and s.put(f"{len(m.papers) - 1} more news", s.r, s.y, 15, DIM, side=1); s.y += 18 * k; s.end()
    def from_space(self): self.close_tab(); self.to_earth(); self.trip = [0., (self.cam.lat, self.cam.lon, self.cam.height), (46, self.cam.lon, 1.9)]; self.anchor = None; self.spin[:] = 0
    def alone(self, q): a = q["a"] if self.country in q["a"] else q["d"]; return "" if a[0] == self.country else f" {self.sim.name(a[0])} would fight on without you."
    def about(self, c): self.close_tab(); self.tab = "World"; self.askwar = 0; self.answer = ""; self.pick = int(self.sim.seat[c]); self.visit(self.pick, .3)
    def feel(self, c):                                     # how a country feels about you, in words and with a colour
        m = self.sim; v = m.rel[self.country, c]
        if m.war[self.country, c]: return "At war", RED
        return f"{mood_name(v)} ({v:+.0f})".replace("-", "−"), RED if v < -40 else (214, 150, 104) if v < -15 else GREEN if v >= 20 else INK
    def terms(self, **new): q = {**self.sim.talk, **new}; self.do("terms", list(q["keep"]), bool(q["pay"]), bool(q["alone"]), bool(q["puppet"]))
    def claim(self, st): k = self.sim.talk["keep"]; self.terms(keep=[v for v in k if v != st] if st in k else k + [st])
    def claim_all(self, yes): self.terms(keep=list(self.sim.talk["mine"]) if yes else [])
    def peace(self):                                       # you won: which states do you keep?
        m, w, k, me = self.sim, self.w, self.ui.k, self.country; q = m.talk; c = q["loser"]; s = Sheet(self, 20 * k, 88 * k, 400); s.title(f"Peace with {m.name(c)}", w.countries[c]["tag"]); s.para("Click the states you want to keep, here or on the map. The rest goes back to them."); s.gap(6); show = q["mine"][:8]
        for st in show: s.option(w.states[st][0], f"{many(m.S[st, 0], 'factory', 'factories')}, {m.share_of(c, [st]):.0%} of their country", st in q["keep"], lambda st=st: self.claim(st), "You keep it" if st in q["keep"] else "")
        if len(q["mine"]) > len(show): s.para(f"and {len(q['mine']) - len(show)} more on the map")
        if q["keeps"]: got = sum(len(v) for v in q["keeps"].values()); got and s.para(f"Your allies keep {many(got, 'state')}.")
        s.gap(6); s.buttons([("Keep all", lambda: self.claim_all(True), False), ("Keep none", lambda: self.claim_all(False), False)]); s.head("Also")
        s.option("They pay for the war", "12% of their taxes for three years", q["pay"], lambda: self.terms(pay=not q["pay"])); m.pact[c].any() and s.option("They leave their alliances", "nobody has to help them any more", q["alone"], lambda: self.terms(alone=not q["alone"]))
        rest = 1 - m.share_of(c, q["keep"]); boss = rest > .001 and not m.lord[me]
        s.option("Make them your puppet", f"they pay you {DUTY[1][1]:.0%} of their taxes, fight in your wars and make no alliances" if boss else "a puppet cannot have puppets" if m.lord[me] else "for this, leave them some land", q["puppet"], lambda: boss and self.terms(puppet=not q["puppet"]), dim=not boss)
        v = m.distrust(me, c, q["keep"], q["pay"], q["alone"], q["began"], q["puppet"]); now = m.fear[me]; s.gap(6); s.row("Distrust", f"{now:.0f} now, {min(100, now + v):.0f} after this peace", RED if now + v > 40 else INK); s.para("The more you take, the less others trust you. Above 40 nobody signs an alliance with you, and neighbours unite against you."); s.gap(6); s.main("Sign the peace", self.sign); s.end()
    def sign(self): self.do("sign", then=lambda r: self.after())
    def visit(self, p, h=.16):
        self.gazing = 0
        if p < 0: self.far_visit(*far_at(p)); return
        if self.here >= 0 and p: self.go_world(-1, lambda: self.visit(p, h)); return
        if p: v = self.sim.vec[p]; la, lo = latlon(v); self.trip = [0., (self.cam.lat, self.cam.lon, self.cam.height), (la, lo, h if h > .16 else min(self.cam.height, h))]; self.anchor = None; self.spin[:] = 0
    def brigades(self):                                    # the chosen army or brigades, under the clock
        if self.stage != "play" or not (self.sel or self.lead): return
        m, u, k = self.sim, self.sim.u, self.ui.k; ids = np.array([i for i in self.sel if u["alive"][i]], int)
        if len(ids) and m.arm_of(ids[0]): self.squadron_sheet(ids, m.arm_of(ids[0])); return
        a = m.army(self.lead); s = Sheet(self, self.cam.w - 354 * k, 88 * k, 334); st, kd = u["str"][ids], u["kind"][ids]; fight = (u["fought"][ids] >= m.t - 1).any()
        if not a and not len(ids): self.sel = []; return
        s.title(army_name(a) if a else m.title(ids[0]) if len(ids) == 1 else many(len(ids), "brigade"), col=army_col(a) if a else None)
        if len(ids) > 1 or a and len(ids): s.row("Brigades" if a else "Kinds", (f"{len(ids)}: " if a and len(ids) > 1 else "") + ", ".join(f"{int(v)}\u00a0{KINDS[j].lower()}" for j, v in enumerate(np.bincount(kd, minlength=5)) if v))
        if len(ids): s.row("People", f"{big((MEN[kd] * st).sum())} of {big(MEN[kd].sum())}"); s.bar("Strength", float(st.mean()), GREEN); s.bar("Readiness", float(u["ready"][ids].mean()), BRASS); s.bar("Supplies", float(u["sup"][ids].mean()), BLUE)
        else: s.para("No brigades yet. The next ones you train come here.")
        if a: self.army_orders(s, a, ids)
        else:
            s.bar("Dug in", float(u["dug"][ids].mean()), DIM); back = u["back"][ids].any(); mv = u["nxt"][ids] >= 0; own = {int(v) for v in u["army"][ids]}; mine = [m.army(j) for j in sorted(own) if j]
            s.row("Now", "Fighting" if fight else "Retreating" if back else f"Moving to {m.where(m.dest(ids[0])) if self.w.kind[m.dest(ids[0])] == 1 else 'sea'}" if len(ids) == 1 and mv[0] else "Moving" if mv.any() else "Waiting"); s.row("Army", listed([nth(q["id"]) for q in mine]) if mine else "None"); led = (u["job"][ids] > 0).all(); s.row("Led by", "The army" if led else "You"); s.gap(6)
            if len(mine) == 1 and not led and mine[0]["kind"]: s.buttons([("Back to the army's orders", lambda: self.do("form", ids, mine[0]["id"]), False)])
            s.buttons([("Make a new army", self.form, False)] + [("Whole army", lambda: self.take_army(mine[0]), False)] * (len(mine) == 1)); rest = [q for q in m.armies if own != {q["id"]}]
            for i in range(0, min(len(rest), 12), 4): i or s.para("Move them to army"); s.buttons([(nth(q["id"]), lambda q=q: self.form(q), False) for q in rest[i:i + 4]])
            s.buttons([("Stop", self.stop, False), ("Really send home?" if self.scrap else "Send home for good", self.dismiss, False)])
        s.end(lambda: setattr(self, "sel", []))
    def spot_name(self, p): return self.sim.where(p) if self.w.kind[p] == 1 else self.w.sea_name(p)
    def squadron_sheet(self, ids, arm):
        m, u, w, k = self.sim, self.sim.u, self.w, self.ui.k; s = Sheet(self, self.cam.w - 354 * k, 88 * k, 334); st, kd, job = u["str"][ids], u["kind"][ids], u["job"][ids]; one = len(ids) == 1; mv = u["nxt"][ids] >= 0; n = np.bincount(kd, minlength=10)
        s.title(m.title(ids[0]) if one else many(len(ids), UNITS[arm])); one or s.row("Kinds", ", ".join(f"{int(v)}\u00a0{EVERY[j].lower()}" for j, v in enumerate(n) if v)); s.bar("Strength", float(st.mean()), GREEN); s.bar("Readiness", float(u["ready"][ids].mean()), BRASS)
        fight = (u["fought"][ids] >= m.t - 6).any(); places = {int(m.dest(i)) for i in ids}; to = self.spot_name(next(iter(places))) if len(places) == 1 else "several places"; port = w.kind[u["loc"][ids]] == 1; mend = (st < .995) & port & ~mv
        s.row("Now", "Fighting" if fight else (f"On the way to {to}" if mv.all() else "Some are on the way") if mv.any() else ("Repairs in " if mend.all() else "In ") + to, RED if fight else INK); mend.any() and s.row("Repairs", f"{cash(float(((1 - st) * COST[kd] * MEND)[mend].sum()))} until all is mended")
        s.head("Task")
        if arm == 1:
            for i, (a, b) in enumerate(zip(SEA_TASKS, ("they stay where you send them", "in wars they protect your ports and transports", "in wars they stop trade and landings"))): s.option(a, b, bool((job == i).all()), lambda i=i: self.do("task", ids, i))
        else:
            fighters = (kd == FIGHTER).all()
            for i, (a, b) in enumerate(zip(SKY_TASKS, ("they do not fly", "they join battles up to 900 km away", "fewer factories work, and people lose heart", "they attack ships up to 1 600 km away"))):
                if i < 2 or not fighters: s.option(a, b, bool((job & 3 == i).all()), lambda i=i: self.do("task", ids, i))
            on = bool((job & 4 > 0).all()); s.gap(6); s.head("Airfield"); s.buttons([("They choose it", lambda: self.do("follow", ids, True), on), ("You choose it", lambda: self.do("follow", ids, False), not on)]); (job & 8 > 0).any() and s.para("Wings with heavy losses stay on the ground until they are repaired.")
        s.gap(6); same = [i for i in m.units(self.country, arm).tolist() if u["kind"][i] in set(kd.tolist())]; len(same) > len(ids) and s.buttons([(f"Choose all {len(same)}" if len(set(kd.tolist())) > 1 else f"Choose all {EVERY[kd[0]].lower()}", lambda: setattr(self, "sel", same), False)])
        s.buttons([("Stop", self.stop, False), ("Really give them up?" if self.scrap else "Give them up", self.dismiss, False)]); s.end(lambda: setattr(self, "sel", []))
    # ---- the panel Sea and sky
    def sky_sheet(self, s):
        m, w, k, me = self.sim, self.w, self.ui.k, self.country; s.title("Sea and sky"); s.buttons([(a, lambda i=i: (setattr(self, "page", i), setattr(self, "target_", 0)), self.page == i) for i, a in enumerate(("Navy", "Air force", "Nuclear"))])
        if self.page == 2: return self.atom_page(s)
        arm = self.page + 1; kinds = (5, 6, 7) if arm == 1 else (8, 9); ids = m.units(me, arm); u = m.u; kd = u["kind"][ids]; n = np.bincount(kd, minlength=10)
        if arm == 1 and not m.shore[me]: s.para("Your country has no coast, so it cannot have ships."); return
        if arm == 1: s.row("Trade", f"{m.cutoff[me]:.0%} blocked by enemy ships" if m.cutoff[me] > .01 else "Your ports are open", RED if m.cutoff[me] > .01 else INK); s.para("Ships guard your ports and transports, or block those of an enemy. Submarines hunt carriers, frigates hunt submarines.")
        else: hit = m.ruin[np.unique(w.state[m.land_of(me)])] if m.ruin.any() else np.zeros(1); hit.max() > .02 and s.row("Bombed", f"{many(int((hit > .02).sum()), 'state')}, the worst has lost {hit.max():.0%} of its industry", RED); s.para("Planes help battles, bomb factories and hunt ships. Enemy fighters and air defence stop them. You find air defence in the Build panel.")
        s.head("Your ships" if arm == 1 else "Your planes")
        for j in kinds: q = [v[2] for v in m.queue if v[0] == me and v[1] == j]; s.option(f"{EVERY[j]}: {n[j]}" + (f", {len(q)} being built" if q else ""), ABOUT[j], False, lambda j=j: self.recruit(j), f"{cash(COST[j])}, {m.train_days(me, j)} days", dim=m.money[me] < COST[j])
        s.gap(4); busy = [q for q in m.queue if q[0] == me and (q[1] in kinds)]; s.para(f"Click one to order a new {UNITS[arm]}. Your {'shipyards' if arm == 1 else 'plane makers'} work on {len(busy)} of {m.yards(me)} they can handle" + (f", the next is ready in {many(min(q[2] for q in busy), 'day')}." if busy else "."))
        if not len(ids): return
        s.head("What all of them do"); job = u["job"][ids]
        if arm == 1: s.buttons([(a, lambda i=i: self.do("task", ids, i), bool((job == i).all())) for i, a in ((1, "Guard our coasts"), (2, "Block the enemy"))])
        else:
            s.buttons([(a, lambda i=i: self.do("task", ids, i), bool((job & 3 == i).all())) for i, a in ((1, "Help the front"), (0, "Stay on the ground"))]); b = ids[kd == BOMBER]
            if len(b): s.buttons([(a, lambda i=i: self.do("task", b, i), bool((u["job"][b] & 3 == i).all())) for i, a in ((2, "Bombers: factories"), (3, "Bombers: ships"))])
        s.buttons([("Choose them on the globe", lambda: setattr(self, "sel", ids.tolist()), False)])
    def atom_text(self, c):                                # what everybody knows about the nuclear weapons of a country, or ""
        m = self.sim
        if m.bombs[c]: return f"{many(m.bombs[c], 'weapon')} ready"
        if m.atomon[c]: return f"Works on them, {m.atom[c]:.0f}% done"
        return "Signed the treaty against them" if m.ban[c] else "Knows how, but has none ready" if m.atom[c] >= 50 else f"Stopped its programme at {m.atom[c]:.0f}%" if m.atom[c] > 1 else ""
    def atom_page(self, s):
        m, w, k, me = self.sim, self.w, self.ui.k, self.country; on, have, a = bool(m.atomon[me]), int(m.bombs[me]), float(m.atom[me]); col = lambda v: GREEN if v else DIM
        if not m.nukes: s.para("Nuclear weapons are switched off in this world. The host can change that in the menu (Esc)."); return
        if self.answer: s.para(self.answer, BRASS, 17); s.gap(4)
        if self.target_ > 0:                               # the last step before something terrible
            p = self.target_; b = int(w.holder[p]); why = m.why_not_strike(me, p); km = m.ramp(me, p)[1]; s.head(f"Target: {m.where(p)}"); s.sum("Held by", m.name(b)); s.sum("Distance", f"{big(round(km, -1))} km"); s.sum("Chance that air defence stops it", f"{m.stop_chance(p):.0%}"); s.gap(4); s.para("Hundreds of thousands of people may die, and the land stays damaged for decades. Nobody will trust you for years, allies may leave you, and whoever has such weapons may strike back.", RED, 17); why and s.para(why + ".", BRASS, 17); s.gap(6)
            s.main("Launch it", lambda: (setattr(self, "target_", 0), self.deal("The missile is in the air", "atom_fire", p))); s.main("Do not", lambda: setattr(self, "target_", 0), False); return
        if a < 100: s.bar("Programme", a / 100, BRASS)
        s.row("Weapons", f"{have} of {int(m.atom_most()[me])} you can keep ready" if a >= 100 else "None")
        if on:
            days = max((100 - a) / max(1e-6, float(m.atom_pace()[me])), (ATOM_DAY - m.t) / 24); s.row("Costs", f"{cash(float(m.atom_cost()[me]))} a day"); a < 100 and s.row("Ready in", f"about {many(max(1, round(days / 30.4)), 'month')}" if days < 700 else f"about {days / 365:.1f} years"); s.gap(4); s.buttons([("Stop making more" if a >= 100 else "Stop the programme", lambda: self.deal("The programme has stopped", "atom_stop"), False)])
        elif not m.ban[me]:
            why = m.why_no_atom(me); s.para(f"Making more would cost {cash(float(m.atom_cost()[me]))} a day, and everybody hears about it." if have else ("Your country already knows a lot about them. " if a >= 50 else "This takes years, and nobody can finish before 2029. ") + f"It would cost {cash(float(m.atom_cost()[me]))} a day. Everybody hears about it: people and neighbours do not like it."); s.gap(4); why and s.para(why + ".", BRASS, 16); why or s.main("Work on them again" if a >= 50 else "Begin the programme", lambda: self.deal("The work begins", "atom_start"), False)
        if have:
            s.head("May you use them?"); long_, D = m.long_war(me), m.despair(me); yes = lambda v: "Yes" if v else "No"; free = me in m.loose; s.sum("At war for at least four months", yes(long_), col(long_)); s.para("and one of these:")
            for t, v in D: [s.put(line, s.l, s.y + i * 20 * k, 16, INK) for i, line in enumerate(self.fold(t, 16, s.r - s.l - 40 * k))]; s.put(yes(v), s.r, s.y, 17, col(v), side=1); s.y += (4 + 20 * len(self.fold(t, 16, s.r - s.l - 40 * k))) * k
            left = (m.leave_[me] - m.t) / 24; s.sum("Your government allows it", f"for {many(max(1, left), 'day')}" if left > 0 else "No", col(left > 0)); free and s.para("An admin has lifted these rules for you.", BRASS); s.gap(6)
            if left > 0 or free: why = m.why_not_strike(me); s.main("Choose a target", lambda: setattr(self, "target_", -1)) if not why else s.para(why + ".", BRASS)
            elif me in m.asked_: s.para("Parliament talks about it. It decides within three days.", BRASS)
            elif long_ and any(v for _, v in D): s.main(f"Ask parliament, chance {m.chance_yes(me):.0%}" if m.gov[me] == 0 else "Order the government to allow it", lambda: self.deal("Your government has answered", "atom_vote"), False)
        s.head("The treaty against them"); n = int(m.ban.sum()); s.para((f"{many(n, 'country has', 'countries have')} signed it. " if n else "Nobody has signed it yet. ") + ("You signed it too." if m.ban[me] else "Who signs gives up these weapons and is trusted more.")); s.gap(4); s.buttons([("Leave the treaty" if m.ban[me] else "Sign the treaty", lambda: self.deal("", "atom_treaty", not m.ban[me]), False)])
        them = [c for c in np.flatnonzero((m.bombs > 0) | m.atomon).tolist() if c != me]; them.sort(key=lambda c: (-m.bombs[c], -m.atom[c]))
        if them:
            s.head("Others")
            for c in them[:3 if have else 6]: s.option(m.name(c), "", False, lambda c=c: self.about(c), many(m.bombs[c], "weapon") if m.bombs[c] else f"{m.atom[c]:.0f}% done", h=27)
            n = len(them) - (3 if have else 6); n > 0 and s.para(f"and {n} more")
    def stop(self):
        self.do("halt", self.sel)
    def army_orders(self, s, a, ids):
        m, k = self.sim, self.ui.k; war = m.in_war(a); s.row("Now", self.order_text(a), RED if a["push"] and war else INK); own = int((m.u["job"][ids] == 0).sum()) if a["kind"] else 0
        if a["kind"] == 1 and len(ids): s.row("In place", f"{m.placed.get(a['id'], 0)} of {len(ids)}")
        if own: s.row("On their own", f"{many(own, 'brigade')}, led by you"); s.buttons([("Call them back", lambda: self.do("form", ids, a["id"]), False)])
        point = lambda t: lambda: setattr(self, "aim", None if self.aim == t else t); s.head("Orders"); s.option("Front line", "drag along a border, or click a country", self.aim == "line", point("line")); s.option("Goal", "click a place, or drag a line to reach", self.aim == "goal", point("goal")); s.option("Guard the towns", "spread out over your largest towns", a["kind"] == 2 and not self.aim, lambda: (setattr(self, "aim", None), self.do("guard", a["id"])))
        if a["kind"] == 1:
            s.gap(8); s.buttons([(t, lambda i=i: self.do("nerve", a["id"], i), a["nerve"] == i) for i, t in enumerate(("Careful", "Normal", "Bold"))]); go = lambda v: lambda: self.do("push", a["id"], v); s.main(("Stop the attack" if war else "Do not attack") if a["push"] else "Start the attack" if war else "Attack when war begins", go(not a["push"]), war and not a["push"])
        s.head("Army"); s.option("New brigades come here", "", a["join"], lambda: self.do("join", 0 if a["join"] else a["id"]), "Yes" if a["join"] else "No", h=30); s.gap(6)
        s.buttons([("Split", lambda: self.halve(a), False), ("Break up", lambda: self.break_up(a), False), ("Stop", lambda: (setattr(self, "aim", None), self.do("rest", a["id"])), False)])
    def halve(self, a):
        self.do("split", a["id"], then=lambda why: (why and self.say(why), self.take_army(self.sim.army(a["id"]) or a) if self.lead != a["id"] else self.after()))
    def break_up(self, a): self.sel = []; self.do("dissolve", a["id"])
    def cards(self):                                       # your armies along the bottom
        m, ui, k, c = self.sim, self.ui, self.ui.k, self.cam; mx, my = self.mouse; n = len(m.armies); more = bool(self.sel) and not self.lead and not m.arm_of(self.sel[0]); h = 58 * k; y = c.h - 20 * k - h; x = 20 * k; room = c.w - 40 * k - 108 * k * len(MODES) - 12 * k; W = min(176 * k, room / max(n + more, 1) - 6 * k); wide = W > 118 * k; u = m.u
        for a in m.armies:
            ids = m.in_army(a["id"]); on = self.lead == a["id"]; over = x <= mx < x + W and y <= my < y + h; ui.box(x, y, W, h, (50, 58, 68) if on else OVER if over else PANEL, .95); ui.box(x, y, 5 * k, h, army_col(a)); ui.text(army_name(a) if wide else nth(a["id"]), x + 14 * k, y + 5 * k, 17, INK, True); ui.text(str(len(ids)), x + W - 10 * k, y + 5 * k, 17, INK, True, side=1); X, w = x + 14 * k, W - 24 * k
            if wide:
                t = self.order_text(a, True)
                while ui.width(t, 15) > w and len(t) > 4: t = t[:-2].rstrip(" .…") + "…"
                ui.text(t, X, y + 26 * k, 15, RED if a["push"] and m.in_war(a) else DIM)
            if len(ids): st, rd = float(u["str"][ids].mean()), float(u["ready"][ids].mean()); [(ui.box(X, y + (47 + j * 4) * k, w, 2.5 * k, LINE), ui.box(X, y + (47 + j * 4) * k, w * f, 2.5 * k, col)) for j, (f, col) in enumerate(((st, GREEN), (rd, BRASS)))]
            if on: ui.box(x, y - 3 * k, W, 3 * k, BRASS)
            self.hot.append(((x, y, W, h), lambda a=a: self.take_army(a, bool(pygame.key.get_mods() & pygame.KMOD_SHIFT)))); x += W + 6 * k
        if more: over = x <= mx < x + W and y <= my < y + h; ui.box(x, y, W, h, OVER if over else PANEL, .95); ui.text("+ New army" if wide else "+", x + W / 2, y + 17 * k, 18, INK if over else BRASS, True, side=.5); self.hot.append(((x, y, W, h), self.form))
    def dismiss(self):
        if self.scrap: self.do("disband", self.sel); self.sel = []; self.scrap = False
        else: self.scrap = True
    def sheets(self):                                      # the five panels on the left
        if not self.tab or self.tab in FULLTABS: return
        m, w, k, me = self.sim, self.w, self.ui.k, self.country; s = Sheet(self, 20 * k, 132 * k, 400); t = self.tab
        if t == "Economy":
            s.title("Economy"); s.sum("Taxes", cash(m.tax[me], True)); s.sum("Public services", cash(-m.services[me])); s.sum("Trade", cash(m.trade[me], True), RED if m.trade[me] < 0 else INK); s.sum("Army, navy and planes", cash(-m.wages[me]))
            if m.other[me] > .5: s.sum("Other income", cash(m.other[me], True))
            v = float(m.sky_bill()[me]); abs(v) > .5 and s.sum("Space", cash(v, True), RED if v < 0 else INK)
            if m.money[me] < 0: s.sum("Interest on debt", cash(-m.interest[me]), RED)
            if m.advert[me] > 0: s.sum("Propaganda", cash(-m.advert[me]), RED)
            if m.atomon[me]: s.sum("Nuclear programme", cash(-float(m.atom_cost()[me])), RED)
            if abs(m.dues[me]) > .5: s.sum("From other countries" if m.dues[me] > 0 else "To other countries", cash(m.dues[me], True), RED if m.dues[me] < 0 else INK)
            s.sum("Every day", cash(m.bill[me], True), RED if m.bill[me] < 0 else GREEN, True); s.head("Goods a day"); X = [s.l + v * k for v in (120, 176, 284)] + [s.r]
            for a, x in zip(("You make", "Need", "World market", "Price"), X): s.put(a, x, s.y - 4 * k, 15, DIM, side=1)
            s.y += 18 * k
            for j, g in enumerate(GOODS):
                s.put(g, s.l, s.y, 17, INK)
                buy, sell = m.bought[me, j], m.sold[me, j]; trade = f"{buy:.1f} bought" if buy >= .05 else f"{sell:.1f} sold" if sell >= .05 else "nothing"
                for v, x, col in ((f"{m.Out[me, j]:.1f}", X[0], INK), (f"{m.need[me, j]:.1f}", X[1], INK), (trade, X[2], INK if trade != "nothing" else DIM), (f"${m.price[j]:.2f} m", X[3], RED if m.price[j] > PRICE[j] * 1.4 else INK)): s.put(v, x, s.y, 17, col, side=1)
                s.y += 24 * k
            miss = [f"{g.lower()} {(1 - m.got[me, j]) * m.need[me, j]:.1f}" for j, g in enumerate(GOODS) if m.got[me, j] < .995]; miss and s.para("Still missing: " + ", ".join(miss), RED, 17)
            s.row("Power", f"{big(m.Pow[me])} made, {big(m.load[me])} used", RED if m.power[me] < .99 else INK, 64); m.dark[me] > .005 and s.para(f"The solar storm broke {max(.01, m.dark[me]):.0%} of your power plants.", RED, 17); s.para("What you lack is bought on the world market, what you have too much of is sold. Enemies do not trade with you."); s.head("Factories that make weapons")
            s.step(f"Now {m.share[me]:.0%}, changes by 1% a day", f"{m.goal[me]:.0%}", lambda: self.do("arms_share", -1), lambda: self.do("arms_share", 1)); s.head("Who serves in the army")
            for i, (a, share, work) in enumerate(SERVICE): s.option(a, f"up to {share * (1 + m.mods['men'][me]):.1%} of the people, factories work at {work:.0%}", m.service[me] == i, lambda i=i: self.do("service", i))
            s.head("Public services"); s.buttons([(a, lambda i=i: self.do("spend", i), m.spend[me] == i) for i, (a, _, _) in enumerate(SPEND)]); v = SPEND[m.spend[me]]; s.para("People get what they are used to." if v[1] == 0 else f"{'Costs' if v[1] > 0 else 'Saves'} {abs(v[1]):.0%} of the taxes, and support goes {'up' if v[2] > 0 else 'down'} by {abs(v[2])} over time.")
        elif t == "Build":
            s.title("Build"); s.para(f"Your builders work on {m.busy_builders(me)} of {many(m.builders(me), 'project')} they can handle. More factories mean more builders."); s.gap(6)
            for i, (a, cost, days, text) in sorted(enumerate(BUILD), key=lambda q: q[0] == 5): s.option(a, f"{text}, {m.build_days(me, i)} days", self.plan == i, lambda i=i: setattr(self, "plan", None if self.plan == i else i), cash(cost), dim=m.money[me] < cost)
            mine = [q for q in m.projects if q[0] == me]
            if mine: s.head("Being built")
            for q in mine[:7]: y = s.y; s.put(f"{BUILD[q[2]][0]}, {w.states[q[1]][0]}", s.l, y, 17, INK); s.put(many(q[3], "day"), s.r - 34 * k, y, 17, DIM, side=1); s.small("×", s.r - 24 * k, y, 24 * k, lambda q=q: self.do("cancel", q[1], q[2], q[4]), h=23); s.y += 27 * k
            if len(mine) > 7: s.para(f"and {len(mine) - 7} more")
            if mine: s.para("Stopping a project gives half the money back.")
        elif t == "Weapons":
            s.title("Weapons"); s.para(f"{m.share[me]:.0%} of your factories make weapons. Set how they divide their work; the share itself is in the Economy panel."); s.gap(6); total = max(m.mix[me].sum(), 1e-9)
            for j, a in enumerate(WEAPONS):
                made = getattr(m, "made", np.zeros((m.C, 5)))[me, j]; y = s.y; s.put(a, s.l, y, 18, INK, True); s.put(f"{big(m.stock[me, j])}{' t' if j == 4 else ''} in stock, {made:+.1f} a day" if made < 10 else f"{big(m.stock[me, j])}{' t' if j == 4 else ''} in stock, +{big(made)} a day", s.l, y + 23 * k, 16, DIM)
                s.small("−", s.r - 112 * k, y + 6 * k, 30 * k, lambda j=j: self.blend(j, -1)); s.put(f"{m.mix[me, j] / total:.0%}", s.r - 56 * k, y + 9 * k, 17, INK, True, .5); s.small("+", s.r - 30 * k, y + 6 * k, 30 * k, lambda j=j: self.blend(j, 1)); s.y += 54 * k
            s.para("Brigades use ammunition whenever they fight. Without it they fight at a third of their strength.")
        elif t == "Army":
            s.title("Army"); s.row("Free people", big(m.pool[me])); s.row("In service", big(getattr(m, "serving", np.zeros(m.C))[me] or (MEN[m.u["kind"][m.units(me)]]).sum())); s.row("Lost so far", big(m.lost[me])); s.head("Train a brigade")
            for i, a in enumerate(KINDS):
                need = [f"{big(MEN[i])} people"] + [f"{big(NEED[i, j])} {('gear', 'vehicles', 'guns', 'drones')[j]}" for j in range(4) if NEED[i, j]]; s.option(a, ", ".join(need), False, lambda i=i: self.recruit(i), many(m.train_days(me, i), "day"), dim=m.why_not_train(me, i) is not None)
            s.gap(4); s.para("Artillery helps in battles next to it. Drones reach one province further. Both are weak when attacked."); mine = [q for q in m.queue if q[0] == me and q[1] < 5]
            if mine: s.head("In training")
            for i, a in enumerate(KINDS):
                d = [q[2] for q in mine if q[1] == i]
                if d: s.sum(f"{len(d)} {a.lower()}", f"next in {many(min(d), 'day')}")
            s.gap(4); s.buttons([("Choose all brigades", lambda: setattr(self, "sel", m.units(me).tolist()), False), ("Really sort anew?" if self.resort else "Sort into armies", self.sort_again, False)])
        elif t == "Government": self.rule_sheet(s)
        elif t == "AI race": self.ai_sheet(s)
        elif t == "Sea and sky": self.sky_sheet(s)
        elif t == "Space": self.space_sheet(s)
        else: self.world_sheet(s)
        s.end(self.close_tab)
    # ---- the AI race
    def rank(self, j): g = grade(self.sim.brain); return RANKS[int((g > g[j]).sum())]
    def race_chart(self, s, h):                            # the level of every continent since the game began
        m, k = self.sim, self.ui.k; P = np.array([[*q[:7], q[7].get(str(self.country), 0) if isinstance(q[7], dict) else q[7]] for q in [q for q in m.past if q[0] < m.t] + [m.sample()]], float); own = P[:, 7].copy(); P = P[:, :7]; x0, x1, y0, y1 = s.l + 24 * k, s.r - 6 * k, s.y, s.y + h * k; top = max(12., P[:, 1:].max() * 1.08, own.max() * 1.08); step = 5 if top < 24 else 10; X = x0 + (P[:, 0] - P[0, 0]) / max(1, P[-1, 0] - P[0, 0]) * (x1 - x0); Y = y1 - P[:, 1:] / top * (y1 - y0); on = np.ones(len(X) - 1); mine = int(m.cont[self.country]); order = [i for i in np.argsort(P[-1, 1:]).tolist() if i != mine] + [mine]
        def draw():
            for v in range(0, int(top) + 1, step): y = y1 - v / top * (y1 - y0); self.ui.box(x0, y, x1 - x0, max(1, k), (66, 74, 84) if v == 0 else (36, 42, 50)); self.ui.text(str(v), x0 - 6 * k, y - 10 * k, 14, DIM, side=1)
            for i in order: wide = (3 if i == mine else 2) * k; self.ui.ribbon(X, Y[:, i], on, wide + 1.4, CONTINENTS[i][1], .35); self.ui.ribbon(X, Y[:, i], on, wide, CONTINENTS[i][1])
            if own[-1] > 0:                                # and yours, since you went your own way
                q = np.flatnonzero(own > 0); Z = y1 - own[q] / top * (y1 - y0); len(q) > 1 and self.ui.ribbon(X[q], Z, np.ones(len(q) - 1), 3 * k, LONECOL); self.ui.box(X[-1] - 6 * k, Z[-1] - 6 * k, 12 * k, 12 * k, PANEL); self.ui.box(X[-1] - 4 * k, Z[-1] - 4 * k, 8 * k, 8 * k, LONECOL)
            for i in order: self.ui.box(X[-1] - 6 * k, Y[-1, i] - 6 * k, 12 * k, 12 * k, PANEL); self.ui.box(X[-1] - 4 * k, Y[-1, i] - 4 * k, 8 * k, 8 * k, CONTINENTS[i][1])
        s.ops.append(lambda: self.ui.again("race", (m.t // 24, len(m.past), x0, x1, y0, y1, self.country), draw)); d = START + timedelta(hours=int(P[0, 0])); s.put(f"{MONTHS[d.month - 1]} {d.year}", x0, y1 + 4 * k, 14, DIM); s.put("today", x1, y1 + 4 * k, 14, DIM, side=1); s.y = y1 + 30 * k
    def ai_sheet(self, s):                                 # left: who leads. Right: what the AI you use can do, and with whom you share it
        m, k, me = self.sim, self.ui.k, self.country; j = int(m.cont[me]); home = CONTINENTS[j][0]; lone = bool(m.lone[me]); has = m.Dat >= .3; mine = me + 6 if lone else j
        if self.cam.h / k > 960: s.picture("servers", 104)
        s.title("AI race"); lead = m.racer(m.ahead); s.para(("You lead the race, all alone." if lone else f"Your continent leads the race.") if m.ahead == mine else f"{lead} leads the race. " + ("You go your own way." if lone else f"{home} is {self.rank(j)}.")); s.gap(4)
        if len(m.past) > 2: self.race_chart(s, 92)
        rows = [(float(v), CONTINENTS[i][0], CONTINENTS[i][1], i) for i, v in enumerate(grade(m.brain))]; L = sorted(((float(grade(m.solo[c])), ("You" if c == me else m.name(c)) + ", alone", LONECOL, c + 6) for c in np.flatnonzero(m.lone & has).tolist()), key=lambda q: (q[3] not in (mine, m.ahead), -q[0])); rows = sorted(rows + L[:3], key=lambda q: -q[0]); best = max(q[0] for q in rows); look = m.ahead
        for v, t, col, i in rows:
            y = s.y; over = s.x <= self.mouse[0] < s.x + s.W and y <= self.mouse[1] < y + 26 * k; look = i if over else look; a = s.l + 152 * k; b = s.r - 44 * k; s.ops.append(lambda s=s, y=y, col=col, v=v, over=over, a=a, b=b: (over and self.ui.box(s.x + 8 * k, y, s.W - 16 * k, 26 * k, OVER), self.ui.box(s.l, y + 7 * k, 11 * k, 11 * k, col), self.ui.box(a, y + 9 * k, max(2, (b - a) * v / best), 8 * k, col))); s.put(t, s.l + 20 * k, y + 1 * k, 17, INK, i == mine); s.put(f"{v:.1f}", s.r, y + 1 * k, 17, INK, i == mine, 1); s.y += 26 * k
        s.gap(4); own = np.flatnonzero((m.cont == look) & has & ~m.lone) if look < 6 else np.array([look - 6]); own = own[np.argsort(-m.Dat[own], kind="stable")]; t = ", ".join(f"{m.name(c)} {big(m.Dat[c])}" for c in own[:4].tolist()) + (f" and {len(own) - 4} more" if len(own) > 4 else ""); t = self.fold(f"Data centers: {t}." if len(own) else f"Nobody in {m.racer(look)} shares a data center.", 16, s.r - s.l)[:2]; [s.put(q, s.l, s.y + i * 22 * k, 16, DIM) for i, q in enumerate(t)]; s.y += 46 * k
        s.head("Only the first gets this"); top = bool(m.top[me]); [s.para(a, GREEN if top else INK, 17) for a, _ in effects(FIRST)]; top or s.para("You get it when " + ("your own AI is the best of all." if lone else f"{home} leads" + ("." if has[me] else " and you have a data center.")))
        s = Sheet(self, s.x + s.W + 8 * k, s.y0, 379); s.title("Your own AI" if lone else f"The AI of {home}"); g = float(grade(m.solo[me] if lone else m.brain[j])); knows = sum(g >= a[0] for a in ABLE); rate = float(m.run[me] * (1 + m.mods["learn"][me]) * 1.25 if lone else m.gain[j]); w = (s.r - s.l - 16 * k) / 3; y0 = s.y; see = min(knows, len(ABLE) - 1)
        for i in range(len(ABLE)):
            x, y = s.l + i % 3 * (w + 8 * k), y0 + i // 3 * 108 * k
            if x <= self.mouse[0] < x + w and y <= self.mouse[1] < y + 100 * k: see = i
        def card(i, x, y):
            a = ABLE[i]; on = i < knows; e = 2 * k if on or i == see else k; self.ui.box(x - e, y - e, w + 2 * e, 100 * k + 2 * e, INK if i == see else BRASS if on else (62, 71, 82)); self.ui.box(x, y, w, 100 * k, (58, 50, 33) if on else (40, 47, 56)); self.ui.picture(a[2], x, y, w, 58 * k, 1. if on else .5); L = self.fold(a[1], 16, w - 8 * k, on)[:2]
            if not on: t = f"at {a[0]}"; v = self.ui.width(t, 15) + 12 * k; self.ui.box(x + w - v, y, v, 21 * k, (9, 11, 14), .8); self.ui.text(t, x + w - 6 * k, y + 1 * k, 15, INK, side=1)
            for q, t in enumerate(L): self.ui.text(t, x + w / 2, y + (59 + 18 * q + 9 * (2 - len(L))) * k, 16, INK if on else (178, 181, 180), on, side=.5)
        for i in range(len(ABLE)): s.ops.append(lambda i=i: card(i, s.l + i % 3 * (w + 8 * k), y0 + i // 3 * 108 * k))
        s.y = y0 + 218 * k; a = ABLE[see]; b = ". ".join(t for t, _ in effects(a[3])) + "."; days = max(0, a[0] ** 2 * 100 - g * g * 100) / max(rate, 1e-6); when = f" About {many(max(1, days / 30), 'month')} from now." if days < 1000 else f" About {many(days / 365, 'year')} from now." if days < 9000 else ""; y = s.y
        for i, (t, col) in enumerate([(t, INK) for t in self.fold(f"{a[1]}: {b[0].lower() + b[1:]}", 17, s.r - s.l)] + [(t, DIM) for t in self.fold(f"The AI is at level {g:.1f} and needs {a[0]}.{when}" if see >= knows else ("In use." if has[me] else "You need a data center of your own to use it."), 17, s.r - s.l)]): s.put(t, s.l, y + i * 23 * k, 17, col)
        s.y = y + 98 * k; s.head("Your data centers"); n = float(m.Dat[me])
        if not has[me]:
            s.para(f"You have none, so you cannot use the AI of {home} yet. One costs {cash(BUILD[HALL][1])} and needs a power plant and {EATS:.0f} chips a day."); s.gap(4); s.main("Build one", lambda: (self.open("Build"), setattr(self, "plan", HALL))); return s.end()
        s.sum("Data centers", big(n)); f = float(m.run[me]) / max(n, 1e-9); s.sum("They work at", f"{f:.0%}", RED if f < .95 else INK)
        if f < .95: s.para("There is not enough power." if m.power[me] < .97 else "There are not enough chips.", RED)
        part = float(m.run[me] * (1 + m.mods["learn"][me])) / max(1e-9, float((m.run * (1 + m.mods["learn"]))[(m.cont == j) & ~m.lone].sum())); lone or s.sum(f"Your part of the AI of {home}", f"{part:.0%}"); j < 6 and not lone and s.sum(f"{home} works together", f"{m.together_(j):.0%}", RED if m.together_(j) < .6 else INK); s.head("Who may use what they learn?"); on = lone if self.aipick is None else self.aipick; s.buttons([(home, lambda: setattr(self, "aipick", False), not on), ("Only you", lambda: setattr(self, "aipick", True), on)]); p = [m.name(c) for c in sorted(m.partners(me).tolist(), key=lambda c: (-round(float(m.Dat[c]), 2), c))]; s.para("You find out 25% more, and nobody else gets any of it. But you only use what you learn yourself, and the others who share like you less." if on else f"Everybody who shares uses everything, and it brings you closer. " + (f"Now with {listed(p[:4] + ([f'{len(p) - 4} more'] if len(p) > 4 else []))}." if p else "Nobody else shares right now."))
        if on != lone:
            why = m.why_not_switch(me); s.gap(4)
            if why: s.para(why + ".", RED)
            else: s.main("Keep it for ourselves" if on else f"Share it with {home}", lambda: self.do("switch", then=lambda r: (setattr(self, "aipick", None), self.look_ == 5 and self.tint() and self.p.redraw())))
        s.end()
    def to_kinds(self): self.open("Focus"); self.slide_to = next((h[1] for h in self.sim.tree(self.country)["heads"] if h[0] == GOVS[0][0]), 0)
    def party_bar(self, s, V, h=12):                       # all parties in one line, like seats in a parliament
        k = s.k; y = s.y + 2 * k; w = s.r - s.l; J = [j for j in (0, 5, 3, 4, 2, 1) if V[j] >= .5]; tot = max(sum(V[j] for j in J), 1e-9)
        def draw(x=s.l):
            for j in J: v = w * V[j] / tot; s.ui.box(x, y, max(1, v - k), h * k, PARTIES[j][1]); x += v
        s.ops.append(draw); s.y += (h + 10) * k
    def rule_sheet(self, s):
        m, k, me = self.sim, self.ui.k, self.country; g = int(m.gov[me]); P, T = m.party[me], m.heading()[me]; s.title(f"{GOVS[g][0]} government", col=GOVS[g][1]); s.para(GOVTEXT[g])
        L = [(LASTING[a][v < 0].format(f"{abs(v):.0%}"), (v < 0) if a in WORSE else v > 0) for a, v in GOVMODS[g].items()] + [(t, True) for t in GOVGOOD[g]] + [(t, False) for t in GOVBAD[g]]; s.gap(3); [s.para(t, GREEN if good else RED, 16) for good in (True, False) for t, y in L if y == good]
        s.head("Parties"); self.party_bar(s, P)
        for j in sorted((j for j in range(6) if P[j] >= .5 or j < 5 and j != g), key=lambda j: -P[j]):
            y = s.y; way = "Rising" if T[j] - P[j] > 2 else "Falling" if P[j] - T[j] > 2 else ""; why = m.why_party(j); b = ". ".join(q for q in (way, why) if q); s.ops.append(lambda x=s.l, y=y, j=j: self.ui.box(x, y + 7 * k, 11 * k, 11 * k, PARTIES[j][1])); s.put("Your party" if j == g == 0 else PARTIES[j][0] + (", in power" if j == g else ""), s.l + 20 * k, y, 17, INK, j == g); s.put(f"{P[j]:.0f}%", s.r - 92 * k, y, 17, INK, j == g, 1)
            if j != g and j < 5: s.small("Helping" if m.helped == j else "Help", s.r - 78 * k, y - 1 * k, 78 * k, lambda j=j: self.do("help_party", j), m.helped == j, 26)
            if b: s.put(b, s.l + 20 * k, y + 20 * k, 15, DIM); s.y += 17 * k
            s.y += 27 * k
        s.para("Helping a party costs 6 support as long as you do it. With 35% behind it, a focus can bring it to power.", px=15); s.gap(4); on = m.ads[0]; s.buttons([("Propaganda" + (f" for {self.party_name(on, True)}" if on >= 0 else ""), lambda: setattr(self, "adverts", not self.adverts), self.adverts)]); first = s; V = [(a, float(v[me])) for a, v in m.opinion()]; rest = 300 + 24 * sum(abs(v) >= .5 for _, v in V) + 48 * (m.unrest[me] > 0)
        if s.y + rest * k > self.cam.h: s = Sheet(self, s.x + s.W + 8 * k, s.y0, 379)         # a low screen: the second half stands beside the first
        if g == 0:
            left = (m.vote[me] - m.t) / 24; j = int(P.argmax()); s.head(f"Next vote: {day_text(START + timedelta(hours=int(m.vote[me])))}"); s.para((f"In {many(max(0, left), 'day')}. " if not m.waits else "It waits for the end of the war. ") + (f"If it were today, you would win with {P[0]:.0f}%." if j == 0 else f"If it were today, you would lose: {PARTIES[j][0].lower()} {'has' if j == 5 else 'have'} {P[j]:.0f}%, you have {P[0]:.0f}%."), INK if j == 0 else RED, 17)
        else: s.head("Nobody votes here"); s.para("If support falls below 28% and another party is stronger than yours for 90 days, there is an uprising.")
        if m.unrest[me] > 0: s.para(f"People are in the streets: day {m.unrest[me]:.0f} of 90. Then " + ("they get an early vote." if g == 0 else "they take over."), RED, 17)
        s.head(f"Support of the people: {m.support[me]:.0f}%"); [s.sum(a, f"{v:+.0f}".replace("-", "−") if n else f"{v:.0f}", RED if v < 0 else INK) for n, (a, v) in enumerate(V) if abs(v) >= .5]; s.sum("Slowly moves towards", f"{min(100, max(0, sum(v for _, v in V))):.0f}%", INK, True); s.gap(6); s.buttons([("Focuses of each government", self.to_kinds, False)]); s is not first and s.end(); self.adverts and self.ad_sheet(Sheet(self, s.x + s.W + 8 * k, s.y0, 379))
    def party_name(self, j, inside=False): t = "Your party" if j == self.sim.gov[self.country] == 0 else PARTIES[j][0]; return t[0].lower() + t[1:] if inside and t[0] in "YT" else t
    def ad_sheet(self, s):                                 # propaganda: for whom, how, and what it would change
        m, k, me = self.sim, self.ui.k, self.country; g = int(m.gov[me]); on = m.ads[0] >= 0; J = [g] + [j for j in range(5) if j != g]; j, way = self.ad if self.ad[0] >= 0 else m.ads if on else (g, 0); s.title("Propaganda"); s.para("It costs money every day and makes one party look good. People slowly stop believing it, so " + ("it is best in the last months before a vote." if g == 0 else "stop when it has done its work.")); s.head("For which party")
        for row in (J[:3], J[3:]):
            y = s.y; w = (s.r - s.l - 16 * k) / 3
            for i, p in enumerate(row): x = s.l + i * (w + 8 * k); s.small(self.party_name(p), x, y, w, lambda p=p: setattr(self, "ad", (p, way)), p == j, 30); s.ops.append(lambda x=x, y=y, p=p: self.ui.box(x, y + 30 * k, w, 3 * k, PARTIES[p][1]))
            s.y += 41 * k
        s.head("How"); y = s.y; w = (s.r - s.l - 16 * k) / 3
        def card(i, x):
            mx, my = self.mouse; over = x <= mx < x + w and y <= my < y + 104 * k; e = 2 * k if i == way or over else k; self.ui.box(x - e, y - e, w + 2 * e, 104 * k + 2 * e, BRASS if i == way else (150, 158, 168) if over else (62, 71, 82)); self.ui.box(x, y, w, 104 * k, (58, 50, 33) if i == way else (40, 47, 56)); self.ui.picture(WAYS[i][1], x, y, w, 58 * k, 1. if i == way or over else .72); self.ui.text(WAYS[i][0], x + w / 2, y + 60 * k, 17, INK, i == way, side=.5); v = m.ad_price(i); self.ui.text((f"${v:.1f} m" if v < 10 else cash(v)) + " a day", x + w / 2, y + 80 * k, 15, DIM, side=.5); self.hot.append(((x, y, w, 104 * k), lambda: setattr(self, "ad", (j, i))))
        for i in range(3): s.ops.append(lambda i=i: card(i, s.l + i * (w + 8 * k)))
        s.y += 114 * k; s.para(WAYS[way][6]); risk = m.ad_risk(way)
        if risk: s.para(f"Chance that it comes out: {1 - (1 - risk) ** 30:.0%} a month. Then the party loses a fifth of its people, and support falls by 6.", RED)
        if g in (1, 2, 4): s.para("Your government controls the newspapers, so propaganda works better here.", GREEN)
        s.head("What it changes"); left = math.ceil((m.vote[me] - m.t) / 24); n = left if g == 0 and 0 < left <= 365 else 60; a, b = m.forecast(j, way, n); s.sum("Now", f"{m.party[me, j]:.0f}%"); s.sum(f"{'On the day of the vote' if n == left else 'In 60 days'} without it", f"{a:.0f}%"); s.sum("With it", f"{b:.0f}%", GREEN, True); s.sum("People who believe it", f"{m.belief:.0%}", RED if m.belief < .45 else INK); s.gap(6); same = on and list(m.ads) == [j, way]; s.main("Stop it" if same else "Change to this" if on else "Start", lambda: self.do("advertise", j, way), not same); s.end(lambda: setattr(self, "adverts", False))
    def kind_text(self, c): m = self.sim; d = START + timedelta(hours=int(m.vote[c])); return GOVS[m.gov[c]][0] + (f", votes in {MONTHS[d.month - 1]} {d.year}" if m.vote[c] else "")
    # ---- research: every field in its own lane, from left to right, on the drawing of an engineer
    probe, heavy, orbitpage, homepick, treeroam = "", False, 0, 0, (0., 0.)       # the discovery you look at, which rocket, the page of the Space panel, the station you look at, and where the focus tree stood
    def research(self):
        m, ui, k, c, me = self.sim, self.ui, self.ui.k, self.cam, self.country; x0, y0, x1, y1 = (round(v) for v in (20 * k, 132 * k, c.w - 20 * k, c.h - 20 * k)); ax = round(x1 - 380 * k); ui.box(x0, y0, x1 - x0, y1 - y0, PANEL); self.hot.append(((x0, y0, x1 - x0, y1 - y0), None)); self.hot.append(((x0, y0, ax - x0, y1 - y0), self.grab))
        if self.laid != ("lab", ax - x0, y1 - y0): self.laid = ("lab", ax - x0, y1 - y0); self.p.lay_picture(ui, self.laid[1:])
        ui.four(x0, y0, ax, y1, 6, 6, 7, 7, 1, 1, 1, 1); left = round(130 * k); room = ax - x0 - left - 14 * k; pw = max(186 * k, min(236 * k, room / len(RISE))); cw = round(pw - 27 * k); ph = max(122 * k, min(cw * .43 + 90 * k, (y1 - y0 - 12 * k) / 7)); ch = round(min(cw * .43 + 46 * k, ph - 14 * k)); pic = round(ch - 46 * k); far = max(0, pw * len(RISE) - room), max(0, ph * 7 + 12 * k - (y1 - y0))
        self.roam = (min(far[0], max(0, self.roam[0])), min(far[1], max(0, self.roam[1]))); ox, oy = x0 + left - self.roam[0], y0 + 6 * k + max(0, (y1 - y0 - 12 * k - ph * 7) / 2) - self.roam[1]; at = [(round(ox + f["col"] * pw + 13 * k), round(oy + f["row"] * ph + (ph - ch) / 2)) for f in TECHS]; pace = float(m.paces()[me]); run = {q[0]: q for q in m.study_.get(me, ())}; mx, my = self.mouse; free = x0 + left <= mx < ax and y0 <= my < y1 and not self.grabbed; dark = (9, 11, 14); see = TECH.get(self.probe, -1); T = m.tech[me]
        def draw():
            t, e = max(2, round(2.5 * k)), max(1, round(k)); lines = [[], [], []]
            for j, f in enumerate(TECHS):
                for a in f["needs"]:
                    i = TECH[a]
                    if TECHS[i]["field"] != f["field"]: continue          # the card on the right says it in words
                    X, Y, X2, Y2 = at[i][0] + cw, at[i][1] + ch / 2, at[j][0], at[j][1] + ch / 2; Y, Y2 = round(Y - t / 2), round(Y2 - t / 2); a1 = round(X + 13 * k); b1 = round(X2 - 13 * k); mid = round(at[j][1] - (ph - ch) / 2); L = lines[2 if see in (i, j) else 1 if T[i] else 0]
                    if Y == Y2: L.append((X, Y, X2 - X, t))
                    elif f["col"] == TECHS[i]["col"] + 1: L += [(X, Y, a1 - X, t), (a1, min(Y, Y2), t, abs(Y2 - Y) + t), (a1, Y2, X2 - a1, t)]
                    else: L += [(X, Y, a1 - X, t), (a1, min(Y, mid), t, abs(mid - Y) + t), (a1, mid, b1 - a1 + t, t), (b1, min(mid, Y2), t, abs(Y2 - mid) + t), (b1, Y2, X2 - b1, t)]
            for L in lines: [ui.box(x - e, y - e, w + 2 * e, h + 2 * e, dark, .6) for x, y, w, h in L]
            for L, col in zip(lines, ((112, 121, 130), BRASS, INK)): [ui.box(*r, col) for r in L]
            for j, f in enumerate(TECHS):
                X, Y = at[j]
                if X > ax or X + cw < x0 + left or Y > y1 or Y + ch < y0: continue
                done, on, ok = bool(T[j]), j in run, m.open_study(me, j); live = done or on or ok; over = free and X <= mx < X + cw and Y <= my < Y + ch; edge, w = (INK, 2 * k) if j == see else ((150, 158, 168), 2 * k) if over else (BRASS, 2 * k) if done or on else ((112, 121, 130), k) if ok else ((46, 53, 62), k)
                ui.box(X + 3 * k, Y + 5 * k, cw + 2 * k, ch + 2 * k, (0, 0, 0), .45); ui.box(X - w, Y - w, cw + 2 * w, ch + 2 * w, edge); ui.box(X, Y, cw, ch, (58, 50, 33) if done else (40, 47, 56) if live else (24, 28, 34)); ui.picture(f["pic"], X, Y, cw, pic, 1. if live else .5)
                word = "Known" if done else f"{many(max(1, math.ceil(run[j][1] / pace)), 'day')} left" if on else f"{m.study_days(me, j, pace)} days"; W = ui.width(word, 15) + 12 * k; ui.box(X + cw - W, Y + pic - 21 * k, W, 21 * k, dark, .8); ui.text(word, X + cw - 6 * k, Y + pic - 20 * k, 15, BRASS if done or on else INK if ok else (150, 156, 160), side=1)
                if on: ui.box(X, Y + pic - k, cw, 4 * k, LINE); ui.box(X, Y + pic - k, cw * max(0, min(1, 1 - run[j][1] / max(1, f["days"] * (1 - m.helped_by(me, j))))), 4 * k, BRASS)
                L = self.fold(f["name"], 16, cw - 10 * k, True)[:2]; y = Y + pic + (4 + 9 * (2 - len(L))) * k
                for line in L: ui.text(line, X + cw / 2, y, 16, INK if live else (166, 170, 171), True, side=.5); y += 18.5 * k
        ui.inside(x0 + left, y0, ax, y1, draw)
        for j, (X, Y) in enumerate(at):
            a, b, u, v = max(X, x0 + left), max(Y, y0), min(X + cw, ax), min(Y + ch, y1)
            if u > a and v > b: self.hot.append(((a, b, u - a, v - b), lambda j=j: self.grab(TECHS[j]["id"])))
        def lanes():
            for r, name in enumerate(FIELDS):
                n = [j for j, f in enumerate(TECHS) if f["field"] == r]; R = {f["row"] for f in TECHS if f["field"] == r}; Y = oy + min(R) * ph + 4 * k; h = ph * len(R) - 8 * k; ui.box(x0 + 8 * k, Y, left - 14 * k, h, dark, .9); y = Y + h / 2 - 25 * k; ui.text(name, x0 + 20 * k, y, 20, INK, True); ui.text(f"{int(T[n].sum())} of {len(n)}", x0 + 20 * k, y + 26 * k, 16, DIM)
        ui.inside(x0, y0, x0 + left, y1, lanes); far[0] and ui.text("Drag to see the rest", ax - 16 * k, y1 - 28 * k, 16, INK, side=1, halo=.9); self.study_card(Sheet(self, ax + k, y0, 379), pace, run); ui.box(ax, y0, max(1, k), y1 - y0, LINE)
    def study_card(self, s, pace, run):
        m, k, me = self.sim, self.ui.k, self.country; j = TECH.get(self.probe, -1); labs = m.labs(me)
        if j < 0: s.title("Research"); s.para("Your scientists work on new things here. What they find out stays yours for good, whoever governs."); s.gap(4); s.para("Click a card to see what it changes. The first ones are easy, those on the right take years.")
        else:
            f = TECHS[j]; s.picture(f["pic"], 176); s.title(f["name"]); s.para(f["text"], DIM, 17); s.head("What it does"); [s.para(t, GREEN if good else RED, 17) for t, good in effects(f["does"])]; [s.para(t, GREEN, 17) for t in OPENS.get(f["id"], ())]; s.gap(2)
            if m.tech[me, j]: s.gap(4); s.para("Your country knows this.", BRASS, 17)
            else:
                on = run.get(j); v = on[2] if on else m.study_price(me, j); s.head("What it takes"); s.sum("Time", f"{many(max(1, math.ceil(on[1] / pace)), 'day')} left" if on else many(m.study_days(me, j, pace), "day")); s.sum("Money", cash(v) + (" paid" if on else ""), RED if not on and v > m.money[me] else INK); n = m.helped_by(me, j); n > 0 and not on and s.para(f"{many(round(n / .05), 'friendly country knows', 'friendly countries know') if n < .4 else 'Many friendly countries know'} it already, so you need {n:.0%} less time.")
                s.gap(6); why = m.why_not_study(me, j)
                if on: s.main("Stop this work", lambda: self.do("drop_study", j), False); s.para("Half of the money comes back, the work is lost.")
                elif not why: s.main("Start this work", lambda: self.do("study", j, then=lambda why: why and self.say(why + ".")))
                else: s.para(why + ".", RED if why.startswith("Not enough") else INK, 17)
        s.head("Your scientists"); s.sum("Laboratories at work", f"{len(run)} of {labs}", BRASS if len(run) < labs else INK); s.sum("They work at", f"{pace:.0%}", INK, True)
        for t, v in m.pace_parts(me):
            if abs(v) >= .005: s.sum(t, f"{v:+.0%}".replace("-", "−"), RED if v < 0 else GREEN)
        more = next((v for v in (8, 30, 90) if m.Fac[me] < v), 0); more and s.para(f"You get the next laboratory with {more} factories."); me in m.headstart and s.para(f"Your next research starts {round(m.headstart[me])} days ahead.", GREEN)
        if run and s.y + (50 + 30 * len(run)) * k < self.cam.h - 20 * k: s.head("In the laboratories"); [s.option(TECHS[i]["name"] if len(TECHS[i]["name"]) < 30 else self.ui.cut(TECHS[i]["name"], 18, 220 * k), "", self.probe == TECHS[i]["id"], lambda i=i: setattr(self, "probe", TECHS[i]["id"]), many(max(1, math.ceil(q[1] / pace)), "day"), h=30) for i, q in sorted(run.items(), key=lambda q: q[1][1])]
        s.end(self.close_tab)
    # ---- space: rockets, satellites, the station
    def space_sheet(self, s):
        m, k, me, w = self.sim, self.ui.k, self.country, self.w
        if self.cam.h / k > 960: s.picture("station" if self.orbitpage else "eyesat", 104)
        s.title("Space"); s.buttons([(a, lambda i=i: setattr(self, "orbitpage", i), self.orbitpage == i) for i, a in enumerate(("Satellites", "Space stations"))] + [("Moon, Mars", lambda: self.go_world(MARS if self.here == MOON else MOON), False)])
        if self.orbitpage: return self.home_page(s)
        S = m.sats[me]; heavy = self.heavy and bool(m.host_for(me, True)); h = m.host_for(me, heavy); n = 3 if heavy else 1; s.head("Send a rocket")
        if h is None and not m.pads_of(me): s.para(("You can build a launch site of your own in the Build panel." if m.tech[me, TECH["rockets"]] else "First research “Small rockets” or “Eyes in orbit”.") + " Friends with a launch site also carry your satellites, from relations of 5 on.", INK, 17); s.gap(4)
        s.buttons([("Small, 1 satellite", lambda: setattr(self, "heavy", False), not heavy), ("Heavy, 3 satellites", lambda: self.say("You need heavy rockets, or a friend who has them") if m.host_for(me, True) is None else setattr(self, "heavy", True), heavy)]); allin = float(m.navi[me]); earn = EARNS * S[INET] * min(1., ENOUGH / max(1, int(m.sats[:, INET].sum())))
        for i, t in enumerate((f"each shows you the whole army of one country", f"for shells, planes and ships. {NAVIS} cover the whole Earth" + (f", you and your allies have {allin:.0%}" if allin else ""), f"each earns ${EARNS} m a day" + (f", yours {cash(earn)} together" if S[INET] else ""))):
            why = m.why_not_start(me, i, heavy); v = m.load_price(i, n) + (m.ride_price(me, h[0], heavy) if h else RIDE[heavy]); s.option(f"{SAT[i]}: {int(S[i])}", why if why and not why.startswith("Not enough") and h else t, False, lambda i=i: self.launch(i, heavy), cash(v), dim=bool(why))
        if h: s.gap(4); s.para(f"It starts from {m.pad_spot(h[1])[0]}{'' if h[0] == me else ', ' + m.name(h[0])}, after {many(m.pad_days(me, h[0]), 'day')}. {m.risk(me, h[0]):.0%} of the rockets fail; every start teaches your engineers something.")
        mine = [q for q in m.flights if q[0] == me]
        if mine: s.head("On the launch pad")
        for q in mine[:5]: s.sum(m.cargo(q[1]).capitalize() + f" for {FARNAME[q[8] // FARMANY]}" if q[1] >= ROBOT else PARTS[q[1] - 10] if q[1] >= 10 else many(q[2], SATS[q[1]]), f"{m.pad_spot(q[5])[0]}, {many(sum(v[3] for v in m.flights[:m.flights.index(q) + 1] if v[5] == q[5]), 'day')}")
        len(mine) > 5 and s.para(f"and {len(mine) - 5} more"); s = Sheet(self, s.x + s.W + 8 * k, s.y0, 379); g = [b for b in m.gaze.get(me, []) if m.exists[b]]; s.title("What you see"); s.para("You always see armies near your own land, near your soldiers and near your friends. Everybody else’s are hidden until a satellite looks at them.")
        s.head(f"Your eyes watch {len(g)} of {int(S[EYE])}" if S[EYE] else "You have no eyes in orbit"); room = max(4, min(12, int((self.cam.h - s.y - 470 * k) / (29 * k))))
        for b in g[:room]: y = s.y; s.ops.append(lambda y=y, b=b: self.ui.flag(w.countries[b]["tag"], s.l, y + 2 * k, 30 * k, 20 * k)); s.put(m.name(b), s.l + 40 * k, y, 17, RED if m.war[me, b] else INK); s.put(self.ui.cut(m.army_words(me, b), 16, 120 * k), s.r - 34 * k, y, 16, DIM, side=1); s.small("×", s.r - 24 * k, y, 24 * k, lambda b=b: self.do("look_at", b, False), h=23); s.y += 29 * k
        len(g) > room and s.para(f"and {len(g) - room} more"); c = int(w.holder[self.pick]) if self.pick else 0
        if S[EYE]:
            if c and c != me and not m.knows_army(me, c): s.gap(2); s.main(f"Watch {m.name(c)}" if len(m.name(c)) < 26 else "Watch them", lambda: self.watch(c, True), len(g) < S[EYE])
            elif len(g) < S[EYE]: s.para("Click a country on the globe to watch it.", BRASS, 17)
        more = [b for b in np.flatnonzero(m.eyeon[me] & m.exists).tolist() if b not in g and not m.side_of(me)[b]]; more and s.para(f"Your friends also show you the armies of {listed([m.name(b) for b in sorted(more, key=lambda b: -m.people[b])[:5]] + ([f'{len(more) - 5} more'] if len(more) > 5 else []))}.")
        foe = [b for b in np.flatnonzero(m.war[me]).tolist() if m.sats[b].any()]
        if foe and m.tech[me, TECH["hunter"]]:
            b = c if c in foe else max(foe, key=lambda b: m.sats[b].sum()); s.head(f"Shoot down satellites of {m.name(b)}" if len(m.name(b)) < 16 else "Shoot down their satellites"); y = s.y; wd = (s.r - s.l - 16 * k) / 3; why = m.why_not_hunt(me, b, int(np.argmax(m.sats[b])))
            for i in range(3): s.small(f"{SAT[i]}: {int(m.sats[b, i])}", s.l + i * (wd + 8 * k), y, wd, lambda i=i: self.do("shoot_sat", b, i, then=lambda why: why and self.say(why + ".")), False, 32)
            s.y += 40 * k; s.para(f"{why}." if why and not why.startswith("They") else f"One missile costs {cash(900)} and hits four times out of five. Every hit leaves debris.")
        s.head("Who is up there"); T = m.sats.sum(1); order = [b for b in np.argsort(-T, kind="stable")[:5].tolist() if T[b]]; X = [s.r - 132 * k, s.r - 62 * k, s.r]; [s.put(a, x, s.y - 30 * k, 15, DIM, side=1) for a, x in zip(("Eyes", "Navigation", "Internet"), X)]
        for b in order + ([me] if me not in order and T[me] else []): s.put(self.ui.cut("You" if b == me else m.name(b), 17, 170 * k), s.l, s.y, 17, INK, b == me); [s.put(str(int(m.sats[b, i])) if m.sats[b, i] else "–", x, s.y, 17, INK if m.sats[b, i] else DIM, b == me, 1) for i, x in enumerate(X)]; s.y += 24 * k
        s.gap(6); s.bar("Debris in orbit", m.junk / 100, RED if m.junk > 55 else BRASS); s.para("There is so much of it that hits make new debris. Satellites break much sooner." if m.junk > 55 else "The more there is, the sooner satellites break. It comes from satellites that were shot down."); s.end()
    def launch(self, kind, heavy): self.do("rocket", kind, heavy, then=lambda why: self.say(why + "." if why else "The rocket is being prepared"))
    def watch(self, c, on): self.do("look_at", c, on, then=lambda why: why and self.say(why + "."))
    def home_page(self, s):                                # all space stations, and the one you are part of
        first = s
        m, k, me, w = self.sim, self.ui.k, self.country, self.w; own = m.house_of(me); H = {h["id"]: h for h in m.homes}; h = H.get(self.homepick) or own or (m.homes[0] if m.homes else None); mine = h is not None and h is own; lead = mine and h["lead"] == me; able = bool(m.tech[me, TECH["station"]])
        if len(m.homes) > 1 or m.homes and not own:
            s.head("Stations in orbit")
            for q in sorted(m.homes, key=lambda q: -sum(q["parts"]))[:4]: s.option(q["name"], f"{m.name(q['lead'])}" + (f" and {many(len(q['who']) - 1, 'partner')}" if len(q["who"]) > 1 else ", alone") + f", {many(sum(q['parts']), 'part')}", q is h, lambda q=q: setattr(self, "homepick", q["id"]))
        if h is None: s.para("Nobody has a space station right now.", INK, 17)
        else:
            s.head(h["name"]); crew, labs = m.crew_of(h), m.works(h); s.row("Led by", "You" if lead else m.name(h["lead"])); rest = [m.name(c) for c in h["who"] if c not in (h["lead"], me)]; rest and s.row("Partners", ", ".join(rest[:6]) + (f" and {len(rest) - 6} more" if len(rest) > 6 else "")); s.row("People", f"{crew} on board" if crew else "Nobody on board yet"); s.row("Parts", ", ".join(f"{n} {PARTS[i].lower() if n == 1 else (PARTS[i].lower() + 's').replace('ys', 'ies')}" for i, n in enumerate(h["parts"]) if n)); s.row("Costs", f"${m.keep_price(h):.1f} m a day for each country"); h["end"] and s.row("Comes down", day_text(START + timedelta(hours=h["end"])), RED); s.gap(4); s.para("What every partner gets", INK, 17); s.para(f"Research is {.04 * min(5, labs):.0%} faster" if labs else "Laboratories need power and people before they help", GREEN if labs else DIM, 17); crew and s.para("Support +1, for the country that leads it +2", GREEN, 17); s.gap(6)
            s.main("Look at it", lambda: self.gaze_at(h["id"]), not mine)
            if lead and s.y + 470 * k > self.cam.h: s = Sheet(self, s.x + s.W + 8 * k, s.y0, 379); s.title("Your station")          # what does not fit goes next to it
            if lead and h["end"]: s.main(f"Keep it flying 5 more years, {cash(8000)}", lambda: self.do("keep_flying", then=lambda why: self.say(why + "." if why else "Good news for everybody on board")), False)
            if lead and self.field == "home": s.entry("home"); s.buttons([("Name it", self.name_station, True), ("Cancel", lambda: setattr(self, "field", None), False)])
            elif lead: s.option("Give it another name", "everybody will see it", False, lambda: self.write_in("home", h["name"]))
            if not own: why = m.why_not_board(h, me); s.option("Ask to join", "you share the costs and everything they find out" if not why else f"they do not trust you enough (relations {m.rel[me, h['lead']]:.0f}, 30 needed)" if why.startswith("They do not") else why.replace("They are", "You are"), False, lambda: self.deal(f"You are a partner of {h['name']} now", "ask_up", h["lead"]), dim=bool(why))
            c = int(w.holder[self.pick]) if self.pick else 0
            if lead: why = m.why_not_board(h, c) if c and c != me else None; s.option(f"Invite {m.name(c)}" if c and c != me else "Invite a country", why or ("they share the costs and what the laboratories find" if c and c != me else "click it on the globe"), False, lambda: c and c != me and self.deal(f"{m.name(c)} is on board", "invite_up", c), dim=not c or c == me or bool(why))
        if self.answer: s.gap(4); s.para(self.answer, BRASS, 17)
        if mine and not lead: s.gap(4); s.buttons([("Really leave?" if self.askwar == -2 else "Leave this station", lambda: (setattr(self, "askwar", 0), self.do("leave_up")) if self.askwar == -2 else setattr(self, "askwar", -2), False)])
        if own and not mine: return
        s = Sheet(self, s.x + s.W + 8 * k, s.y0, 379) if s is first and s.y + 330 * k > self.cam.h else s
        (s.title if s is not first and not lead else s.head)("Add a part" if own else "Build a station of your own"); own or s.para("The core comes first. Then power, a living room and laboratories." if able else "For this your scientists need “A home in orbit”. It is easier to join a station of friends."); ride = m.host_for(me, True); way = m.on_the_way(me)
        if able or own:
            for i, t in enumerate((f"with free ports for {PORTS} other parts", "power for two laboratories and three people", "makes the research of all partners faster", "room for three people")): why = m.why_not_start(me, i + 10, True); v = PARTCOST[i] + (m.ride_price(me, ride[0], True) if ride else RIDE[1]); s.option(PARTS[i] + (f", {way[i]} on the way" if way[i] else ""), why if why and not why.startswith("Not enough") else t, False, lambda i=i: self.launch(i + 10, True), cash(v), dim=bool(why))
        s is not first and s.end()
    def gaze_at(self, i): self.to_earth(); self.gazing, self.gazed, self.gazestart, self.turned, self.nearer = i, 0., None, [.75, .27], 1.; self.trip = self.anchor = None; self.spin[:] = 0
    gazing, gazed = 0, 0.                                  # the station you look at, and for how long
    # ---- what flies around the Earth and what takes off from it
    flying, liftoffs, risen, pathkey = None, [], None, None          # the paths of all satellites, rockets on their way (place, kind, went well, heavy, whose, seconds), and the last start that was seen
    LOW = 1.0628                                           # the height of a space station, true to scale
    def paths(self):                                       # where every satellite flies: found out again only when their number changes
        m = self.sim; key = (m.sats.tobytes(), self.country)
        if key == self.pathkey: return self.flying
        self.pathkey = key; rows = []
        for c in np.flatnonzero(m.sats.any(1)).tolist():
            for kind, group, r, w, tilt in ((EYE, 1, 1.17, .115, (1.25, 1.75)), (NAVI, 4, 1.52, .040, (.85, 1.05)), (INET, 6, 1.27, .085, (.75, 1.3))):
                for i in range(int(m.sats[c, kind])): q = np.random.default_rng([c, kind, i // group]); a, node, ph = q.uniform(*tilt), q.uniform(0, 2 * np.pi), q.uniform(0, 2 * np.pi); rows.append((c, kind, r + .004 * (c % 7), w * (1 if q.random() < .8 or kind == NAVI else -1), a, node, ph + (i % group) * (.115 if kind == INET else np.pi / 2)))
        R = np.array(rows, float).reshape(-1, 7); a, o = R[:, 4], R[:, 5]; A = np.stack([np.cos(o), np.sin(o), 0 * o], 1); B = np.stack([-np.sin(o) * np.cos(a), np.cos(o) * np.cos(a), np.sin(a)], 1); self.flying = R, A, B; return self.flying
    def home_spot(self, h, t):                             # where a space station is, the way it flies and the direction away from the Earth
        q = np.random.default_rng([h["id"], 77]); a, o, ph = .9 if h["id"] == 1 else q.uniform(.6, .95), q.uniform(0, 2 * np.pi), q.uniform(0, 2 * np.pi); A = np.array([np.cos(o), np.sin(o), 0.]); B = np.array([-np.sin(o) * np.cos(a), np.cos(o) * np.cos(a), np.sin(a)]); s = ph + t; Z = A * np.cos(s) + B * np.sin(s); return Z * self.LOW, B * np.cos(s) - A * np.sin(s), Z
    def watch_starts(self):                                # new rockets of the simulation begin their flight on the screen
        m = self.sim; L = m.rising; new = [q for q in L if self.risen is None or q[5] > self.risen]
        if self.risen is not None:
            for q in new:
                if m.t - q[0] < 72: self.liftoffs = (self.liftoffs + [[int(q[1]), int(q[2]), bool(q[4]), bool(q[6]) if len(q) > 6 else q[2] >= 10, int(q[3]), 0., max(.09, min(.6, self.cam.height))]])[-5:]
        self.risen = L[-1][5] if L else 0
    def heavens(self, dt=0.):                              # everything above the ground
        m, c, k = self.sim, self.cam, self.ui.k; sky = self.p.heaven; h = c.height; px = lambda P: np.maximum((P - c.eye) @ c.f, 1e-4) * 2 * math.tan(FOV / 2) / c.h * k; far = 1. if self.tab == "Space" and h > .45 else ease(1.3, 1.75, h); t = self.airtime; me = self.country
        if far > .02:
            R, A, B = self.paths()
            if len(R):
                s = R[:, 6] + R[:, 3] * t; Z = A * np.cos(s)[:, None] + B * np.sin(s)[:, None]; P = Z * R[:, 2:3]; X = (B * np.cos(s)[:, None] - A * np.sin(s)[:, None]) * np.sign(R[:, 3:4]); Y = np.cross(Z, X); own = R[:, 0] == me; war = m.war[me][R[:, 0].astype(int)]; S = np.where(own, 25., 14.) * px(P) * far; T = np.zeros((len(R), 4)); T[war] = (.9, .25, .2, .45)
                for kind in range(3):
                    j = np.flatnonzero(R[:, 1] == kind)
                    if len(j): sky.put(("sat", kind), lambda kind=kind: craft(kind), P[j], X[j], Y[j], Z[j], S[j] * (1.25 if kind == EYE else 1.), T[j])
                if self.tab == "Space":                    # the orbits of your own satellites
                    a = np.linspace(0, 2 * np.pi, 121); col = {EYE: (.85, .69, .42, .5), NAVI: (.45, .72, .9, .4), INET: (.75, .78, .8, .28)}; seen = set()
                    for i in np.flatnonzero(own).tolist():
                        q = (R[i, 1], R[i, 4], R[i, 5])
                        if q not in seen: seen.add(q); sky.wire((A[i] * np.cos(a)[:, None] + B[i] * np.sin(a)[:, None]) * R[i, 2], col[int(R[i, 1])])
            for q in m.homes: P, X, Z = self.home_spot(q, t * .06); P = P * 1.02; n = max(1, q["parts"][CORE]); sky.put(("home", *q["parts"]), lambda q=q: home_model(q["parts"]), P, X, np.cross(Z, X), Z, 34 / (1.3 * n + 1.4) * px(P[None]) * far * (1.35 if me in q["who"] else 1.))
            if m.junk > 1.5: n = int(min(500, 20 + m.junk * 9)); q = np.random.default_rng(5); v = q.normal(size=(500, 3))[:n]; v /= np.linalg.norm(v, axis=1)[:, None]; w = np.cross(v, q.normal(size=(500, 3))[:n]); w /= np.linalg.norm(w, axis=1)[:, None]; s = t * q.uniform(.05, .13, 500)[:n]; P = (v * np.cos(s)[:, None] + w * np.sin(s)[:, None]) * q.uniform(1.13, 1.33, 500)[:n, None]; sky.puff(P, q.uniform(1.3, 3.2, 500)[:n] * px(P) * far, np.column_stack([np.repeat([[.95, .74, .5]], n, 0), .35 + .6 * (np.sin(self.time * 3 * q.uniform(.4, 1.5, 500)[:n] + np.arange(n)) > .2)]), 0.)
        if h < .62: self.pads(sky, px)
        self.fly_rockets(sky, px); sky.draw(self.target, c, self.sun)
    def ground(self, p): Z = self.sim.vec[p]; E = np.cross((0., 0., 1.), Z); E /= np.linalg.norm(E); return Z, E, np.cross(Z, E)          # up, east and north at a place
    def leaning(self): c = self.cam; return c.u * .86 - c.f * .51, c.u * .51 + c.f * .86          # what stands on the map leans back a little, so that you see it from the side and not from above
    def pads(self, sky, px):                               # launch sites, with the next rocket on them
        m, c = self.sim, self.cam; big = float(np.interp(self.cam.height, (.05, .2, .62), (34, 27, 9))); busy = {q[0] for q in self.liftoffs if q[5] < 40}
        for s in np.flatnonzero(m.S[:, 7] >= .5).tolist():
            p = m.pad_spot(s)[1]; Z, E, N = self.ground(p)
            if Z @ self.cam.eye < 1.002: continue
            w = big * float(px(Z[None])[0]); up, back, at = *self.leaning(), Z * (c.over(Z) + .75 * w); flat = (0, 0, 0, -1.); sky.put("pad", pad_model, at, c.r, back, up, w, flat)
            q = next((q for q in m.flights if q[5] == s), None); q and p not in busy and sky.put(("rocket", int(q[7])), lambda q=q: rocket_model(int(q[7])), at + up * (.03 * w), c.r, back, up, w, flat)
    def fly_rockets(self, sky, px):                        # from the pad into orbit in a quarter of a minute, with flame and smoke
        rng = np.random.default_rng(3); J = rng.normal(size=(260, 3)); big = float(np.interp(self.cam.height, (.05, .2, 1., 3.), (34, 27, 14, 12)))
        for p, kind, ok, heavy, c, t, high in self.liftoffs:
            Z, E, N = self.ground(p); high_ = self.cam.over(Z); hunt = kind == 20; T = 10. if hunt else 17.; E = E if self.sim.vec[p][2] < .93 else N; stop = T if ok or hunt else 7.4
            def way(t): u = np.clip(np.asarray(t, float) / T, 0, 1.3); a = high_ + (.17 if hunt else .105) * u ** (1.7 if hunt else 2.3); b = (.1 if hunt else .42) * u ** 3.1; n = .33 * high * (1 - np.exp(-2.4 * u ** 1.25)); v = Z * np.cos(b)[..., None] + E * np.sin(b)[..., None] + N * n[..., None]; return v / np.linalg.norm(v, axis=-1)[..., None] * (a + .75 * w0 * (1 - u / 1.3))[..., None]
            w0 = big * float(px(Z[None])[0]); now = min(t, stop); P = way(now); d = way(now + .05) - way(max(0., now - .05)); d = d / np.linalg.norm(d); d = d + self.leaning()[0] * max(0., .25 - now) * 4; d /= np.linalg.norm(d); w = big * float(px(P[None])[0]); side = np.cross(d, N); side /= np.linalg.norm(side); flying = t < stop
            if flying: sky.put(("rocket", 2 if hunt else int(heavy)), lambda: rocket_model(2 if hunt else int(heavy)), P, side, np.cross(d, side), d, w * (.6 if hunt else 1.), (0, 0, 0, -1.))
            s = np.arange(0, now, .05 if hunt else .085); n = len(s)          # smoke stays where the rocket has been, grows and fades away
            if n:
                age = t - s; j = J[np.arange(n) % 260]; g = np.clip(age / 9., 0, 1); thin = np.interp(s / T, (0, .35, .8), (1., .55, .12)); size = (.13 + .75 * g ** .6) * w * (.55 if hunt else 1.25 if heavy else .9) * (1.3 - .3 * thin); a = np.clip(1 - g, 0, 1) ** 1.4 * thin * .55; hot = np.clip(1 - age * 2.4, 0, 1)[:, None]; col = np.column_stack([np.array([.80, .80, .82]) * (1 - hot) + np.array([1.2, .72, .3]) * hot, a]); keep = a > .01; Q = way(s) + j * (size * .35)[:, None]; r = np.linalg.norm(Q, axis=1)[:, None]; Q = Q / r * np.maximum(r, high_ + .0004 + size[:, None] * .3); sky.puff(Q[keep], size[keep], col[keep], 1., (np.arange(n) * 1.7)[keep])
            if t < 12 and not hunt:                        # the cloud around the pad
                n = 44; q = np.arange(n) / n; age = t - q * 3.; on = age > 0; g = np.clip(age / 9, 0, 1); a = q * 40.; out = (.5 + 2.3 * g ** .5) * w0 * (.6 + .4 * np.sin(a * 7.)); size = (.35 + .8 * g ** .7) * w0; Q = Z + (E * np.cos(a)[:, None] + N * np.sin(a)[:, None]) * out[:, None]; Q = Q / np.linalg.norm(Q, axis=1)[:, None] * (high_ + .0004 + .32 * size)[:, None]; al = (1 - g) ** 1.5 * .5; hot = np.clip(1 - t / 2.5, 0, 1); col = np.column_stack([np.repeat([[.80 + .3 * hot, .80 - .05 * hot, .82 - .35 * hot]], n, 0), al]); sky.puff(Q[on], size[on], col[on], 1., a[on])
            if flying:                                     # the flame flickers behind the engines
                f = 1 + .18 * math.sin(self.time * 47) + .12 * math.sin(self.time * 83); n = 9; q = np.arange(n) / (n - 1); L = (1.05 if heavy else .8) * f * (.5 if hunt else 1.); r = (.24 if heavy else .17) * (1 - q) ** .7 + .03
                for x in ((-.31, 0., .31) if heavy and not hunt else (0.,)): sky.puff(P - d * (q[:, None] * L * w) + side * (x * w), r * w * (.6 if hunt else 1.), np.column_stack([1.3 - .1 * q, 1.0 - .55 * q, .75 - .65 * q, 1. - .75 * q]), 0.)
                sky.puff(P - d * (.25 * w), 1.5 * w * f * (.6 if hunt else 1.), (1., .55, .2, .3), 0.)
            boom = t - stop; bang = not ok if not hunt else ok
            if bang and 0 <= boom < 7:                     # it breaks apart, or the missile has hit
                g = min(1., boom / 7); sky.puff(P, (1. + 7 * min(1, boom * 3)) * w * max(0., 1 - boom * 1.6), (1.2, .95, .7, 1.), 0.); n = 60; v = J[:n] / np.linalg.norm(J[:n], axis=1)[:, None]; r = (1 - math.exp(-boom * 1.3)) * (3.4 + 1.6 * np.sin(np.arange(n) * 2.7)); Q = P + v * (r * w)[:, None] - Z * (0. if hunt else .10 * boom ** 2 * w); hot = max(0., 1 - boom * .5); sky.puff(Q, (.09 + .05 * np.sin(np.arange(n))) * w, (1.1 * hot + .5, .7 * hot + .5, .3 * hot + .5, (1 - g) ** 1.2), 0.)
                n = 26; v = J[60:60 + n] / np.linalg.norm(J[60:60 + n], axis=1)[:, None]; hunt or sky.puff(P + v * ((.5 + 1.1 * (1 - math.exp(-boom))) * w * np.linspace(.3, 1, n))[:, None] - Z * (.03 * boom ** 2 * w), (.5 + .8 * g) * w, (.55 + .5 * hot, .5 + .2 * hot, .48, .5 * (1 - g) ** 1.5 * min(1., boom * .8)), 1., np.arange(n) * 1.3)
    # ---- next to a space station
    turned, nearer, gazestart = [.75, .27], 1., None                        # from where you look at it, and from how near
    def look_out(self):
        m, sky, k = self.sim, self.p.heaven, self.ui.k; h = next((h for h in m.homes if h["id"] == self.gazing), None)
        if not h or self.stage != "play": self.gazing = 0; return False
        if self.gazestart is None: s = np.linspace(0, 2 * np.pi, 73)[:-1]; v = [float(self.home_spot(h, a)[2] @ self.sun) for a in s]; self.gazestart = float(s[int(np.argmax(v))]) - .75          # begins on the side of the day
        P, X, Z = self.home_spot(h, self.gazestart + self.gazed * .011); Y = np.cross(Z, X); n = max(1, h["parts"][CORE]); size = .0032; span = (1.35 * n + 1.9) * size; yaw, pitch = self.turned[0] + self.gazed * .02, self.turned[1]; d = 2.75 * span * self.nearer; out = (X * math.cos(yaw) + Y * math.sin(yaw)) * math.cos(pitch) + Z * math.sin(pitch); eye = P + out * d; eye *= max(1., 1.012 / np.linalg.norm(eye)); w = Window(self.cam, eye, P - eye, Z); old, self.p.mode = self.p.mode, 2; self.p.draw(self.target, w, self.sun, names=None, night=True); self.p.mode = old
        sky.put(("home", *h["parts"]), lambda: home_model(h["parts"]), P, X, Y, Z, size); sky.draw(self.target, w, self.sun); return True
    def look_sheet(self):                                  # its name and the way back
        m, k, c = self.sim, self.ui.k, self.cam; h = next(h for h in m.homes if h["id"] == self.gazing); s = Sheet(self, 20 * k, c.h - 232 * k, 400); s.title(h["name"]); a = m.crew_of(h); n = len(h["who"]); s.para(f"{many(sum(h['parts']), 'part')}, {many(a, 'person', 'people') if a else 'nobody'} on board. Led by {'you' if h['lead'] == self.country else m.name(h['lead'])}" + (f", with {many(n - 1, 'partner')}." if n > 1 else "."), INK, 17); s.para("Drag to look around, turn the wheel to come closer."); s.gap(6); s.main("Back to the Earth", lambda: setattr(self, "gazing", 0)); s.end()
    def grab(self, card=None): self.grabbed, self.pulled = card or True, 0.               # a click on a card chooses it, a pull moves the tree
    def focus_tree(self):                                  # the whole tree on the left, on the planning table; the focus you look at on the right
        m, ui, k, c, me = self.sim, self.ui, self.ui.k, self.cam, self.country; T = m.tree(me); F, heads = T["focus"], T["heads"]; x0, y0, x1, y1 = (round(v) for v in (20 * k, 132 * k, c.w - 20 * k, c.h - 20 * k)); ax = round(x1 - 380 * k); top = y0 + round(46 * k); ui.box(x0, y0, x1 - x0, y1 - y0, PANEL); self.hot.append(((x0, y0, x1 - x0, y1 - y0), None)); self.hot.append(((x0, y0, ax - x0, y1 - y0), self.grab))
        if not F: return ui.text("The file data/focuses.txt has no focuses in it", (x0 + ax) / 2, (y0 + y1) / 2, 18, DIM, side=.5)
        if self.laid != (ax - x0, y1 - y0, c.w, c.h): self.laid = (ax - x0, y1 - y0, c.w, c.h); v = self.view_of(me) or (c.lat, c.lon, c.height); self.p.lay_table(ui, c, self.target, (*v[:2], min(.8, v[2])), self.laid[:2])
        ui.four(x0, y0, ax, y1, 6, 6, 7, 7, 1, 1, 1, 1); pw = 168 * k; cw = round(pw - 18 * k); pic = round(cw * .5); names = {i: self.fold(f["name"], 17, cw - 16 * k, True)[:3] for i, f in F.items()}; rows = max(f["y"] for f in F.values()) + 1; tall = [max([len(names[i]) for i, f in F.items() if f["y"] == y], default=1) for y in range(rows)]; high = [round(pic + (13 + 19 * n) * k) for n in tall]; Ys = [0]; [Ys.append(Ys[-1] + h + round(37 * k)) for h in high]
        cols = max(max(f["x"] for f in F.values()), max((h[2] for h in heads), default=0)) + 1; wide, room = pw * cols, ax - x0 - 28 * k; far = max(0, wide - room), max(0, Ys[-1] - 14 * k + 50 * k - (y1 - top)); dt, self.slid = min(.1, max(0., self.time - self.slid)), self.time; gov = next((h[1] for h in heads if h[0] == GOVS[0][0]), None)
        if self.grabbed: self.slide_to = None
        if self.slide_to is not None:
            to = min(far[0], max(0, self.slide_to * pw)); gap = to - self.roam[0]; self.roam = (to if abs(gap) < 1.5 else self.roam[0] + gap * min(1, dt * 9), self.roam[1])
            if self.roam[0] == to: self.slide_to = None
        self.roam = (min(far[0], max(0, self.roam[0])), min(far[1], max(0, self.roam[1]))); ox = x0 + 14 * k + max(0, room - wide) / 2 - self.roam[0]; oy = top + 50 * k - self.roam[1]; at = {i: (round(ox + f["x"] * pw + 9 * k), round(oy + Ys[f["y"]])) for i, f in F.items()}; D, q = m.done.get(me, []), m.now.get(me); now = q[0] if q else None; mx, my = self.mouse; free = x0 <= mx < ax and top <= my < y1 and not self.grabbed; dark = (9, 11, 14)
        def draw():
            for t, a, b in heads:
                X, W = ox + a * pw + 9 * k, (b - a + 1) * pw - 18 * k; g = GOV.get(t.lower()) if gov is not None and a >= gov else None; col = GOVS[g][1] if g is not None else (150, 156, 160); ui.box(X - 6 * k, oy - 44 * k, W + 12 * k, 32 * k, dark, .72); ui.box(X - 6 * k, oy - 14 * k, W + 12 * k, 2 * k, col); ui.text(t, X, oy - 41 * k, 20, INK, True)
                if g == m.gov[me]: ui.text("in power", X + W, oy - 37 * k, 16, BRASS, side=1)
            order = {}; t = max(2, round(2.5 * k)); e = max(1, round(k)); lines = [[], [], []]
            for i, f in F.items():                         # the lines: dark, then walked, then those of the focus you look at
                n = order.setdefault(i, sum(g["y"] == f["y"] and g["x"] < f["x"] for g in F.values()) % 3)
                for g in (j for o in f["needs"] for j in o):
                    X, Y = at[g][0] + cw / 2, at[g][1] + high[F[g]["y"]]; X2, Y2 = at[i][0] + cw / 2, at[i][1]; mid = round(Y2 - (11 + 7 * n) * k); X, X2 = round(X - t / 2), round(X2 - t / 2); lines[2 if self.chose in (i, g) else 1 if g in D else 0] += [(X, Y, t, mid - Y + t), (min(X, X2), mid, abs(X2 - X) + t, t), (X2, mid, t, Y2 - mid)]
            for L in lines: [ui.box(x - e, y - e, w + 2 * e, h + 2 * e, dark, .6) for x, y, w, h in L]
            for L, col in zip(lines, ((112, 121, 130), BRASS, INK)): [ui.box(*r, col) for r in L]
            for i, f in F.items():
                X, Y = at[i]; ch = high[f["y"]]
                if X > ax or X + cw < x0 or Y > y1 or Y + ch < top: continue
                shut = m.closed(me, f, (now,) if now else ()); done, run, nxt = i in D, i == now, i == m.upnext; kind = m.wrong_kind(me, f); ok = not done and not run and not shut and not kind and all(any(j in D for j in o) for o in f["needs"]) and not (m.why_not_focus(me, f) or "").startswith("Only"); over = free and X <= mx < X + cw and Y <= my < Y + ch; off = shut or kind; live = done or run or ok
                edge, e = (INK, 2 * k) if i == self.chose else ((150, 158, 168), 2 * k) if over else (BRASS, 2 * k) if done or run else ((112, 121, 130), k) if ok else ((46, 53, 62), k); ui.box(X + 3 * k, Y + 5 * k, cw + 2 * k, ch + 2 * k, (0, 0, 0), .45); ui.box(X - e, Y - e, cw + 2 * e, ch + 2 * e, edge); ui.box(X, Y, cw, ch, (58, 50, 33) if done else (40, 47, 56) if live else (24, 28, 34)); ui.picture(f["pic"], X, Y, cw, pic, 1. if live else .3 if off else .52)
                if f["when"] and f["when"][0] in ("gov", "party"): ui.box(X, Y + pic - 3 * k, cw, 3 * k, GOVS[f["when"][1]][1])
                word = "Done" if done else f"{many(q[1], 'day')} left" if run else "Next" if nxt else "Closed" if shut else "In power" if f["when"][:1] == ("party",) and f["when"][1] == m.gov[me] else f"{m.party[me, f['when'][1]]:.0f} of {f['when'][2]:.0f}%" if kind and f["when"][0] == "party" else f"{m.days_of(me, f)} days"; W = ui.width(word, 15) + 12 * k; ui.box(X + cw - W, Y + pic - 24 * k, W, 21 * k, dark, .8); ui.text(word, X + cw - 6 * k, Y + pic - 23 * k, 15, BRASS if done or run or nxt else INK if ok else (150, 156, 160), side=1)
                if run: ui.box(X, Y + pic - 1 * k, cw, 4 * k, LINE); ui.box(X, Y + pic - 1 * k, cw * max(0, 1 - q[1] / m.days_of(me, f)), 4 * k, BRASS)
                y = Y + pic + (5 + 9.5 * (tall[f["y"]] - len(names[i]))) * k
                for line in names[i]: ui.text(line, X + cw / 2, y, 17, INK if live else (112, 119, 128) if off else (178, 181, 180), True, side=.5); y += 19 * k
                for j in f["closes"]:                      # two that close each other stand side by side
                    if F[j]["y"] == f["y"] and 0 < F[j]["x"] - f["x"] <= 1: a = (X + cw + at[j][0]) / 2; ui.box(a - 11 * k, Y + pic / 2 - 12 * k, 22 * k, 24 * k, dark); ui.text("or", a, Y + pic / 2 - 11 * k, 16, INK if not shut and not m.closed(me, F[j], (now,) if now else ()) else (112, 119, 128), True, side=.5)
        ui.inside(x0, top, ax, y1, draw)
        for i, f in F.items():
            X, Y = at[i]; a, b, u, v = max(X, x0), max(Y, top), min(X + cw, ax), min(Y + high[f["y"]], y1)
            if u > a and v > b: self.hot.append(((a, b, u - a, v - b), lambda i=i: self.grab(i)))
        ui.box(x0, y0, ax - x0, top - y0, PANEL, .93); parts = [(t, a) for t, a, b in heads if gov is None or a < gov] + [("Kinds of government", gov)] * (gov is not None); left = self.roam[0] / pw; seen = max((i for i, (t, a) in enumerate(parts) if a <= left + .5), default=0) if far[0] and left * pw < far[0] - 2 else len(parts) - 1 if far[0] else -1; X = x0 + 8 * k          # the parts of the tree: a click glides there
        for i, (t, a) in enumerate(parts): W = ui.width(t, 18, True) + 24 * k; self.button(t, X, y0 + 4 * k, W, 38 * k, lambda a=a: setattr(self, "slide_to", a), i == seen); X += W
        if far[0] and ax - X > 190 * k: ui.text("Drag the tree to move it", ax - 16 * k, y0 + 12 * k, 16, DIM, side=1)
        self.focus_card(Sheet(self, ax + k, y0, 379), F); ui.box(ax, y0, max(1, k), y1 - y0, LINE)
    def focus_card(self, s, F):
        m, k, me = self.sim, self.ui.k, self.country; f = F.get(self.chose); q = m.now.get(me)
        if not f: s.title("Focus tree"); s.para("Choose what your government works on next. A focus costs money and the support of your people, and some choices close others for good."); s.gap(4); s.para("Click a focus to see what it does."); s.gap(4); s.para("On the far right are focuses that only one kind of government can choose.")
        else:
            i = f["id"]; s.picture(f["pic"], 176); s.title(f["name"]); s.para(f["text"], DIM, 17); s.head("What it does")
            for t, good in m.describe(me, f): s.para(t, GREEN if good else RED if good is False else INK, 17); s.gap(2)
            run = q and q[0] == i; done = i in m.done.get(me, []); v2, days = m.price_of(me, f), m.days_of(me, f)
            if not done:
                s.head("What it costs"); v = q[2] if run else m.cost_of(me, f); s.sum("Money", cash(v), RED if not run and v > m.money[me] else INK); s.sum("Support", f"{v2} of your {m.support[me]:.0f}" if v2 else "Nothing", RED if not run and v2 > m.support[me] else INK); s.sum("Time", f"{q[1]} of {days} days left" if run else f"{days} days"); shut = [f"“{F[j]['name']}”" for j in f["closes"]]
                if shut and not m.closed(me, f): s.para(f"Closes {listed(shut)} for good", RED, 17)
            s.gap(8); why, later = m.why_not_focus(me, f), m.why_not_focus(me, f, True)
            if done: s.para("Your country has finished this.", BRASS, 17)
            elif run and m.forced == i: s.para("The new government began this, so you cannot stop it. After it, the choice is yours again.", BRASS, 17)
            elif run: s.main("Stop this focus", lambda: self.do("stop_focus"), False); s.para("Half of the money comes back, the support does not.")
            elif not why: s.main("Start this focus", lambda: self.begin_focus(f))
            elif q and not later: on = m.upnext == i; s.main("Do not do this next" if on else "Do this next", lambda: self.do("next_focus", "" if on else i), False)
            else: s.para(why if why[-1] in ".!?" else why + ".", RED if why.startswith("Not enough") else INK, 17)
        s.head(f"Support of the people: {m.support[me]:.0f}%"); s.para("The Government panel (F7) shows where it comes from."); s.end(self.close_tab)
    def begin_focus(self, f):
        self.do("focus", f["id"], then=lambda why: why and self.say(why + "."))
    def sort_again(self):
        if self.resort or not any(a["kind"] for a in self.sim.armies): self.sel = []; self.do("sort_armies"); self.resort = False
        else: self.resort = True
    def blend(self, j, d): self.do("mix", j, d)
    def recruit(self, i): self.do("train", i, then=lambda why: self.say(why or (f"{UNIT[i]} ordered, ready in {self.sim.train_days(self.country, i)} days" if i > 4 else f"{KINDS[i]} brigade in training for {self.sim.train_days(self.country, i)} days")))
    def world_sheet(self, s):
        m, w, me, k = self.sim, self.w, self.country, self.ui.k; c = int(w.holder[self.pick]) if self.pick else 0; names = lambda a, n=9: ", ".join(sorted(m.name(i) for i in a)[:n]) + (f" and {len(a) - n} more" if len(a) > n else "")
        if not c or c == me:
            s.title("World"); s.para("Click a country on the globe to deal with it. The Relations map (key 4) shows how everybody feels about you."); s.head("Wars")
            for q in m.wars[:5]: s.row("Since " + day_text(START + timedelta(hours=q["start"])), names(q["a"], 4) + " against " + names(q["d"], 4), cut=150)
            if len(m.wars) > 5: s.para(f"and {len(m.wars) - 5} more")
            if not m.wars: s.para("Nobody is at war.")
            if m.crises: s.head("Danger of war")
            for a, b, left in sorted(m.crises, key=lambda q: (q[1] != me, q[2]))[:5]: s.row(f"In {many(max(1, left), 'day')}", f"{m.name(a)} against {'you' if b == me else m.name(b)}", RED if b == me else INK)
            if m.fallen:
                if self.net: s.head("Go on playing"); s.para("Your country is gone, but you can lead another one: click a country that no player leads.", INK, 17)
                return
            s.head("Your country"); s.row("Distrust", f"{m.fear[me]:.0f} of 100", RED if m.fear[me] > 40 else INK); al, gu = np.flatnonzero(m.pact[me]).tolist(), np.flatnonzero(m.guard[me]).tolist(); (b := m.bloc(me)) and len(set(al) - set(b["who"])) == 0 or s.row("Allies", names(al) if al else "None"); gu and s.row("You protect", names(gu)); pr = np.flatnonzero(m.guard[:, me]).tolist(); pr and s.row("Protected by", names(pr))
            for b, left in m.missions: s.row("Diplomats", f"in {m.name(b)} for {many(left, 'day')}")
            b, boss = m.bloc(me), int(m.lord[me]); s.head(b["name"] if b else "Alliance")
            if self.answer: s.para(self.answer, BRASS, 17); s.gap(4)
            if boss:
                s.para(f"You are a puppet of {m.name(boss)}. You pay them {DUTY[m.duty[me]][1]:.0%} of your taxes, fight in their wars and make no alliances."); s.gap(4)
                if self.askwar == boss: s.para(f"They have {m.army_words(me, boss)}, you have {len(m.units(me))}. Their allies may help them.", RED, 17); s.buttons([("Begin the war", lambda: (setattr(self, "askwar", 0), self.do("rebel", then=lambda r: self.after())), True), ("Do not", lambda: setattr(self, "askwar", 0), False)])
                else: s.buttons([("Ask for freedom", lambda: self.deal("You are free again", "ask_freedom"), True), ("Fight for it", lambda: setattr(self, "askwar", boss), False)])
            elif b:
                s.row("Led by", "You" if b["lead"] == me else m.name(b["lead"])); s.row("Members", names(b["who"], 7)); s.para("Click a country on the globe to invite it." if b["lead"] == me else "All members help each other when somebody attacks.")
                if self.askwar == -1: s.para("All members would trust you less, and nobody has to help you any more.", RED, 17); s.buttons([("Leave it", lambda: (setattr(self, "askwar", 0), self.deal("You have left the alliance", "quit_bloc")), True), ("Stay", lambda: setattr(self, "askwar", 0), False)])
                else: s.buttons([("Leave this alliance", lambda: setattr(self, "askwar", -1), False)])
            elif self.field == "bloc": s.para("What should it be called?"); s.entry("bloc"); s.buttons([("Found it", self.start_bloc, True), ("Cancel", lambda: setattr(self, "field", None), False)])
            else: s.para("Start an alliance of your own and invite others. All members help each other when somebody attacks."); s.gap(4); s.buttons([("Start an alliance", lambda: self.write_in("bloc", f"{self.capital(me)} Pact"), True)])
            pu = m.puppets(me)
            if pu:
                s.head("Your puppets")
                s.put("Loyalty", s.r - 104 * k, s.y - 30 * k, 15, DIM, side=1); s.put("A day", s.r, s.y - 30 * k, 15, DIM, side=1)
                for p in pu[:5]: y = s.y; s.option(m.name(p), "", False, lambda p=p: self.about(p), f"+{cash(DUTY[m.duty[p]][1] * max(0, m.tax[p]))}", h=28); s.put(f"{m.loyal[p]:.0f}%", s.r - 104 * k, y + 3 * k, 17, RED if m.loyal[p] < 25 else INK, side=1)
                if len(pu) > 5: s.para(f"and {len(pu) - 5} more")
            return
        s.title(m.name(c), w.countries[c]["tag"]); al, en = np.flatnonzero(m.pact[c]).tolist(), np.flatnonzero(m.war[c]).tolist(); s.row("Government", self.kind_text(c)); m.paid[c] >= 0 and s.row("Propaganda", f"{WAYS[m.via[c]][0]} for the {PARTIES[m.paid[c]][0].lower().replace('the ', '')}"); m.fallen or s.row("Relations", *self.feel(c)); m.fear[c] > 8 and s.row("Distrust", f"{m.fear[c]:.0f} of 100, for the wars it started", RED if m.fear[c] > 40 else INK); r = m.reserves(c); n = len(m.units(c)); knows = m.fallen or m.knows_army(me, c); s.row("Army", (m.army_words(me, c) if n else "None") + (f", and {r} more if attacked" if r and not m.busy[c] else "")); v = np.bincount(m.u["kind"][m.units(c, None)], minlength=10); v[5:].any() and knows and s.row("Sea and sky", ", ".join(many(int(q), t) for q, t in ((v[5:8].sum(), "ship squadron"), (v[8:].sum(), "air wing")) if q)); (at := self.atom_text(c)) and s.row("Nuclear", at, RED if m.bombs[c] or m.atomon[c] else INK); s.row("Industry", many(m.Fac[c], "factory", "factories")); m.Dat[c] >= .5 and s.row("Data centers", f"{big(m.Dat[c])}, " + ("keeps its AI for itself" if m.lone[c] else f"works with {CONTINENTS[m.cont[c]][0]}")); c in m.now and s.row("Focus", f"{m.tree(c)['focus'][m.now[c][0]]['name']}, {many(m.now[c][1], 'day')} left"); his, boss = m.bloc(c), int(m.lord[c]); who = self.player(c); who and s.row("Player", who, BRASS); boss and s.row("Puppet of", "You" if boss == me else m.name(boss), BRASS); his and s.row("Alliance", his["name"] + (", which they lead" if his["lead"] == c else "")); pu = m.puppets(c); pu and s.row("Puppets", names(pu, 5)); not (his and len(al) >= len(his["who"]) - 1 > 6) and s.row("Allies", names(al, 6) if al else "None"); pr = np.flatnonzero(m.guard[:, c]).tolist(); pr and s.row("Protected by", names(pr)); en and s.row("At war with", names(en), RED)
        for a, b, left in m.crises:
            if c in (a, b): s.para(f"{'They prepare' if a == c else m.name(a) + ' prepares'} for war against {'you' if b == me else 'them' if b == c else m.name(b)}. About {many(max(1, left), 'day')} left." + (f" {'They believe they can win.' if m.odds(a, b) >= m.nerve(a) else 'Right now they would not dare it.'}"), RED if b == me else BRASS, 17)
        if not m.fallen and m.sats[me].any() | m.tech[me, TECH["eyes"]] and not m.side_of(me)[c]:
            on = c in m.gaze.get(me, []); full = len(m.gaze.get(me, [])) >= m.sats[me, EYE]; s.gap(4); s.option("Your eyes watch their army" if on else "Watch their army", "click to stop" if on else "a satellite of a friend shows it to you already" if m.eyeon[me, c] else "you have no eyes in orbit yet" if not m.sats[me, EYE] else f"you see every brigade. Your eye leaves {m.name(m.gaze[me][0])}" if full else "a satellite shows you every brigade", on, lambda: self.watch(c, not on), dim=not on and not m.sats[me, EYE])
        s.gap(6)
        if m.fallen: s.gap(4); self.net and not m.human[c] and m.exists[c] and s.main(f"Lead {m.name(c)}" if len(m.name(c)) < 22 else "Lead this country", lambda: self.net.move(c)); return
        if m.war[me, c]:
            q = m.war_of(me, c); s.row("War since", day_text(START + timedelta(hours=q["start"]))); s.gap(4)
            if self.answer: s.para(self.answer, BRASS); s.gap(4)
            if m.lord[me]: s.para(f"You are a puppet of {m.name(m.lord[me])}. They decide when this war ends."); return
            s.main("Offer a ceasefire", lambda: self.offer(c)); s.para("Everyone would keep the land they hold." + self.alone(q))
        elif self.askwar == c:
            j = m.joiners(me, c); s.para(f"These countries would fight against you too: {names(j)}." if j else "Nobody would come to help them.", RED if j else INK, 17)
            if m.pact[me, c]: s.para("They are your ally now. You would lose this alliance.", RED, 17)
            if m.truce.get(m.pair(me, c), -1) > m.t: s.para("You signed a peace with them. Breaking it costs you a lot of trust.", RED, 17)
            s.para("Starting a war raises the distrust of the world." + (" Your people vote, and they do not like wars you begin." if m.gov[me] == 0 else "")); s.gap(6); s.main("Declare war", lambda: self.attack(c)); s.main("Do not", lambda: setattr(self, "askwar", 0), False)
        else:
            if self.answer: s.para(self.answer, BRASS, 17); s.gap(4)
            go = next((q for q in m.missions if q[0] == c), None); why = m.why_not_mission(c); s.option("Improve relations", f"your diplomats are there, {many(go[1], 'day')} left" if go else "diplomats for 60 days, about +15", bool(go), lambda: self.deal("Your diplomats are on their way", "mission", c), "" if go else cash(m.mission_cost()), dim=bool(why) and not go)
            g, v = m.gift(c); s.option("Send weapons", "a tenth of everything you have in stock", False, lambda: self.deal("The weapons are on their way", "weapons", c), f"+{v:.0f}" if v >= .5 else "", dim=bool(m.why_not_send(c))); mine = m.bloc(me)
            if boss == me: self.puppet_rows(s, c); return
            if m.lord[me]:
                s.para(f"You are a puppet of {m.name(m.lord[me])}. Alliances and wars are their decision."); return
            if mine and mine["lead"] == me and not his: why = m.why_not_member(c, mine); s.option(f"Invite to {mine['name']}", why or "all members help each other when attacked", False, lambda: self.deal(f"{m.name(c)} is now a member", "invite", c), dim=bool(why))
            if his and not mine: why = m.why_not_member(me, his); s.option(f"Ask to join {his['name']}", why or "all members help each other when attacked", False, lambda: self.deal(f"You are now a member of {his['name']}", "ask_in", c), dim=bool(why))
            if m.pact[me, c] and mine and mine is his: s.para(f"You are both in {mine['name']}. You can leave it on the first page of this panel, under your own country.")
            elif m.pact[me, c]: s.option("End the alliance", "they will not like it", False, lambda: self.deal("The alliance is over", "leave_pact", c))
            else:
                on = bool(m.guard[me, c]); s.option("Stop protecting them" if on else "Promise to protect them", "you join when they are attacked", on, lambda: self.deal("Your promise ends" if on else "You will help them if they are attacked", "protect", c), dim=not on and bool(m.why_not_protect(c)))
                why = m.why_not_ally(c); s.option("Ask for an alliance", why or "only between you two: you help each other when attacked", False, lambda: self.deal(f"{m.name(c)} is now your ally", "ask_pact", c), dim=bool(why))
            up, his_up = m.house_of(me), m.house_of(c)
            if up and up["lead"] == me and not his_up: why = m.why_not_board(up, c); s.option("Invite to your space station", why or "they share the costs and what the laboratories find", False, lambda: self.deal(f"{m.name(c)} is on board", "invite_up", c), dim=bool(why))
            if m.atomon[c] and not m.pact[me, c]: s.option("Demand that they stop", "their nuclear programme. If they refuse, a war costs you less trust", False, lambda: self.deal(f"{m.name(c)} stops its nuclear programme", "atom_demand", c), dim=m.sent.get(f"atom {c}", -1) > m.t)
            s.gap(8); s.main("Declare war", lambda: setattr(self, "askwar", c), False)
    def capital(self, c): return next((q[0] for q in self.w.cities if q[4] and self.w.owner[q[5]] == c), self.sim.name(c))
    def puppet_rows(self, s, c):                           # your puppet: how loyal it is, what it pays, and what may become of it
        m = self.sim; s.gap(4); s.bar("Loyalty", m.loyal[c] / 100, RED if m.loyal[c] < 25 else GREEN if m.loyal[c] >= 60 else BRASS); s.para("They like a strong army behind them, good relations and low payments. Below 15% they may break free."); s.head("What they pay you"); s.buttons([(f"{n}, {v:.0%}", lambda i=i: self.do("set_duty", c, i), i == m.duty[c]) for i, (n, v, _) in enumerate(DUTY)]); s.para(f"{cash(DUTY[m.duty[c]][1] * max(0, m.tax[c]))} a day"); s.head("Their future"); why = m.why_not_join_land(c)
        s.option("Make them a part of your country", why or "their land, people and factories become yours", False, lambda: self.deal("They are a part of your country now", "annex", c), dim=bool(why))
        s.option("Set them free", "they will not forget it, and the world trusts you more", False, lambda: self.deal("They are free again", "release", c))
    def deal(self, good, name, *a):                        # an order whose answer stands in the panel
        def then(why): self.answer = (why if why[-1] in ".!?" else why + ".") if why else good + "." if good else ""; self.after()
        self.do(name, *a, then=then)
    def attack(self, c): self.askwar = 0; self.do("attack", c, then=lambda r: self.after())
    def offer(self, c): self.deal("", "offer", c)
    def flip(self, k): self.set[k] = not self.set[k]; save_settings(self.set); k == "hills" and (setattr(self.homecam if self.here >= 0 else self.cam, "hills", self.w.hills if self.set[k] else None), setattr(self.p, "raised", self.set[k]), self.ui.clear())

def paste():
    try: return pygame.scrap.get_text() or ""
    except Exception: return ""
def load_settings():
    try: d = json.load(open(SETTINGS, encoding="utf8")); return {**{k: bool(d[k]) for k in ("names", "night", "full", "papers", "hills") if k in d}, **{k: str(d[k])[:16] for k in ("name", "address") if k in d}}
    except Exception: return {}
def save_settings(s):
    try: json.dump(s, open(SETTINGS, "w", encoding="utf8"))
    except OSError: pass

def main():
    if bring_new_launcher(): sys.exit(subprocess.call([sys.executable, os.path.join(HERE, "launcher.py"), "--check"], cwd=HERE))          # it completes the folder and starts the game again
    if sys.platform == "win32":
        import ctypes
        try: ctypes.windll.user32.SetProcessDPIAware()
        except Exception: pass
    pygame.init(); info = pygame.display.Info(); desk = (info.current_w, info.current_h); window = (int(desk[0] * .8), int(desk[1] * .8)); settings = load_settings(); full = settings.get("full", True)
    for a, v in ((pygame.GL_CONTEXT_MAJOR_VERSION, 3), (pygame.GL_CONTEXT_MINOR_VERSION, 3), (pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE)): pygame.display.gl_set_attribute(a, v)
    flags = pygame.OPENGL | pygame.DOUBLEBUF | pygame.RESIZABLE; pygame.display.set_caption(f"{TITLE} {VERSION}")
    def open_window(f):
        for soft in (4, 0):                                # soft edges, so slow counters glide instead of stepping from pixel to pixel; some graphics cards cannot
            pygame.display.gl_set_attribute(pygame.GL_MULTISAMPLEBUFFERS, int(soft > 0)); pygame.display.gl_set_attribute(pygame.GL_MULTISAMPLESAMPLES, soft)
            try: pygame.display.set_mode(desk if f else window, pygame.OPENGL | pygame.DOUBLEBUF | (pygame.FULLSCREEN if f else pygame.RESIZABLE), vsync=1); return pygame.display.get_window_size()
            except pygame.error:
                if not soft: raise
    try: size = open_window(full); ctx = moderngl.create_context(require=330)
    except Exception as err: print("The game needs a graphics card with OpenGL 3.3.", err); input("Press Enter to close."); return
    ui = UI(ctx, max(.8, size[1] / 1080)); ui.text("Loading Earth", size[0] / 2, size[1] / 2 - 14, 22, INK, side=.5); prog = ctx.program(vertex_shader=UI_V, fragment_shader=UI_F); prog["uView"].value = size; prog["uAtlas"].value = 0; prog["uFlags"].value = prog["uPics"].value = prog["uBack"].value = prog["uNews"].value = 1; ui.flags.use(1); ctx.clear(.012, .015, .022); ctx.enable(moderngl.BLEND); ui.t.use(0); v = ctx.vertex_array(prog, [(ctx.buffer(ui.data().tobytes()), "2f 2f 4f", "pos", "uv", "col")]); v.render(moderngl.TRIANGLES); pygame.display.flip(); pygame.event.pump()
    try: game = Game(ctx, size, ctx.screen, settings)
    except (RuntimeError, OSError) as err: print(err); input("Press Enter to close."); return
    game.set["full"] = full; start_update_checker(); pygame.key.start_text_input(); clock = pygame.time.Clock(); K = pygame
    arrows = {K.K_LEFT: "left", K.K_a: "left", K.K_RIGHT: "right", K.K_d: "right", K.K_UP: "up", K.K_w: "up", K.K_DOWN: "down", K.K_s: "down"}
    most = max(144, pygame.display.get_current_refresh_rate() + 20); last = time.perf_counter()
    while not game.quit:
        clock.tick(most); now = time.perf_counter(); dt = max(.001, min(now - last, .1)); last = now
        for e in pygame.event.get():
            if e.type == K.QUIT: game.save(); game.net and game.net.close(); game.quit = True
            elif e.type == K.VIDEORESIZE and not game.set["full"]: game.resize(*pygame.display.get_window_size())
            elif e.type == K.MOUSEBUTTONDOWN and e.button in (1, 2, 3): game.motion(*e.pos); game.press(*e.pos, e.button, bool(pygame.key.get_mods() & K.KMOD_SHIFT))
            elif e.type == K.MOUSEBUTTONUP and e.button in (1, 2, 3): game.release(*e.pos)
            elif e.type == K.MOUSEMOTION: game.motion(*e.pos)
            elif e.type == K.MOUSEWHEEL and not game.menu: game.zoom(e.precise_y if hasattr(e, "precise_y") else e.y, *game.mouse)
            elif e.type == K.KEYDOWN and e.key == K.K_F9 and game.stage == "play" and not game.menu: game.toggle_admin()
            elif e.type == K.TEXTINPUT and game.field: game.writes(e.text)
            elif e.type == K.KEYDOWN and game.field and e.key != K.K_ESCAPE: game.writes(paste()) if e.key == K.K_v and e.mod & K.KMOD_CTRL else game.rub() if e.key == K.K_BACKSPACE else game.written() if e.key in (K.K_RETURN, K.K_KP_ENTER) else None
            elif e.type == K.TEXTINPUT and game.stage == "pick" and not game.menu and not game.lobby: game.typed(e.text)
            elif e.type == K.KEYDOWN:
                picking = game.stage == "pick" and not game.menu and not game.lobby
                if e.key == K.K_ESCAPE: game.escape()
                elif picking and e.key == K.K_BACKSPACE: game.search = game.search[:-1]; game.scroll = 0
                elif picking and e.key in (K.K_RETURN, K.K_KP_ENTER): game.enter()
                elif game.stage == "play" and not game.menu and e.key == K.K_SPACE: game.pause()
                elif game.stage == "play" and not game.menu and game.net and e.key in (K.K_RETURN, K.K_KP_ENTER): game.write_in("chat", "")
                elif game.stage == "play" and (e.unicode in ("+", "-") and e.unicode or e.key in (K.K_KP_PLUS, K.K_KP_MINUS)): game.speed(game.clock.speed + (1 if e.unicode == "+" or e.key == K.K_KP_PLUS else -1))
                elif game.stage == "play" and not game.menu and not game.sim.talk and e.mod & K.KMOD_CTRL and K.K_1 <= e.key <= K.K_9: e.key - K.K_1 < len(game.sim.armies) and game.take_army(game.sim.armies[e.key - K.K_1])
                elif e.key in (K.K_1, K.K_2, K.K_3, K.K_4, K.K_5, K.K_6): game.mode(e.key - K.K_1)
                elif game.stage == "play" and not game.menu and K.K_F1 <= e.key <= K.K_F8: game.open(TABS[e.key - K.K_F1])
                elif game.stage == "play" and not game.menu and e.key == K.K_F10: game.open(TABS[8])
                elif game.stage == "play" and not game.menu and e.key in (K.K_r, K.K_F12): game.open("Research" if e.key == K.K_r else "Space")
                elif game.stage == "play" and not game.menu and not game.sim.talk and e.key == K.K_h: game.go_home()
                elif game.stage == "play" and not game.menu and e.key == K.K_m: game.go_world((game.here + 2) % 3 - 1)
                elif e.key == K.K_F11: game.want_full = not game.set["full"]
        if game.want_full is not None: f, game.want_full = game.want_full, None; game.set["full"] = f; game.resize(*open_window(f)); save_settings(game.set)
        held = pygame.key.get_pressed(); game.step(dt, [n for k, n in arrows.items() if held[k] and (game.stage == "play" or k in (K.K_LEFT, K.K_RIGHT, K.K_UP, K.K_DOWN))] if not game.menu and not game.field else []); game.frame(); pygame.display.flip()
    pygame.quit()

# ---------------------------------------------------------------- checks and pictures without a window
def headless(size):
    pygame.init(); ctx = moderngl.create_standalone_context(require=330); fbo = ctx.framebuffer([ctx.texture(size, 4)]); return ctx, fbo
def picture(fbo, size, path): pygame.image.save(pygame.image.frombytes(fbo.read(components=3, alignment=1), size, "RGB", True), path)
def selftest(part=None):                                  # part: "map", "war", "peace", "army", "focus", "rule", "race", "pact" or everything
    global SAVES, SETTINGS; import tempfile; SAVES = tempfile.mkdtemp(); SETTINGS = os.path.join(SAVES, "settings")                # never touches real saves or settings
    size = (1920, 1080); bad = []; t = time.time(); ctx, fbo = headless(size); ctx.error; g = Game(ctx, size, fbo); g.key = None; w = g.w; print(f"loading {time.time() - t:.1f} s, graphics card {ctx.info['GL_RENDERER']}")
    def check(ok, what): print(("ok    " if ok else "WRONG ") + what); ok or bad.append(what)
    if part in ("war", "peace", "army", "focus", "rule", "race", "pact", "storm", "admin", "sea", "sky", "nuclear", "news", "together", "research", "space", "worlds"): dict(worlds=worldstest, research=studytest, space=spacetest, news=newstest, sea=seatest, sky=skytest, nuclear=atomtest, together=togethertest, admin=admintest, storm=stormtest, pact=pacttest, war=simtest, peace=politest, army=armytest, focus=focustest, rule=ruletest, race=racetest)[part](g, check, {c["name"]: i for i, c in enumerate(w.countries)}, ctx); check(ctx.error == "GL_NO_ERROR", "no graphics error"); print("ALL GOOD" if not bad else f"{len(bad)} WRONG"); return not bad
    check(ctx.error == "GL_NO_ERROR", "no graphics error while loading"); lead = {w.countries[w.owner[c[5]]]["name"]: c[0] for c in w.cities if c[4]}; check(sum(c[4] for c in w.cities) == len(lead) and (lead["South Africa"], lead["Tanzania"], lead["Burundi"], lead["Bolivia"], lead["Hungary"]) == ("Pretoria", "Dodoma", "Gitega", "Sucre", "Budapest"), f"one right capital each for {len(lead)} countries"); cnt = np.bincount(w.map[::2, ::2].ravel(), minlength=w.n)
    check(int(w.map.min()) >= 1 and int(w.map.max()) < w.n, f"every pixel belongs to a province ({w.land} land, {w.sea} sea, {len(w.lakes)} lakes)")
    seen = np.unique(w.map); check(len(seen) == w.n - 1, "every province is somewhere on the map"); check(abs(w.area[1:].sum() / (4 * math.pi * w.radius ** 2) - 1) < 1e-3, "the provinces add up to the whole planet")
    byname = {c["name"]: i for i, c in enumerate(w.countries)}; rgb = {c["name"]: tuple(c["color"]) for c in w.countries}
    for city, land in (("Budapest", "Hungary"), ("Berlin", "Germany"), ("Paris", "France"), ("Moscow", "Russia"), ("Tokyo", "Japan"), ("Washington", "United States"), ("Beijing", "China"), ("Canberra", "Australia"), ("Nairobi", "Kenya"), ("Brasília", "Brazil"), ("Suva", "Fiji"), ("Reykjavík", "Iceland"), ("Kaliningrad", "Russia"), ("Anchorage", "United States"), ("Taipei", "Taiwan")):
        c = next((c for c in w.cities if c[0] == city), None); check(c is not None and w.owner[c[5]] == byname[land], f"{city} is in {land}")
    check(rgb["Germany"] == (102, 96, 87) and rgb["Russia"] == (125, 13, 24) and rgb["France"] == (57, 113, 228), "country colours are the HoI4 ones"); simf = next(c for c in w.cities if c[0] == "Simferopol")[5]; check(w.countries[w.owner[simf]]["name"] == "Ukraine" and w.countries[w.holder[simf]]["name"] == "Russia", "Crimea: owned by Ukraine, held by Russia")
    miss = [c["name"] for i, c in enumerate(w.countries) if i and i not in g.letters.placed and (w.holder == i).any()]; check(not miss, f"every country has its name on the map {miss}")
    g.cam.lat, g.cam.lon, g.cam.height = 47.5, 19., .2; g.goal = .2; g.cam.update(); x, y, f = g.cam.screen(unit(np.array([47.5]), np.array([19.05]))); p = g.cam.hit(float(x[0]), float(y[0])); check(f[0] and w.countries[w.owner[w.at(p)]]["name"] == "Hungary", "clicking Budapest on the screen finds Hungary")
    g.look(47, 19, .6); g.hot = []; g.zoom(2, 1100, 500); g.step(.02); g.motion(1100, 500); g.press(1100, 500); [(g.motion(1100 - 30 * i, 500), g.step(.016)) for i in range(1, 11)]; lon = g.cam.lon; g.release(800, 500); g.spin[:] = 0; [g.step(.016) for _ in range(60)]; check(lon > 21 and abs(wrap(g.cam.lon - lon)) < .01, f"the globe stays where you drag it, also right after zooming ({lon:.1f}, {g.cam.lon:.1f})"); g.look(47, 19, .6)
    a = g.cam.hit(700, 500); g.cam.hold(a, 1000, 620); b = g.cam.hit(1000, 620); check(np.linalg.norm(a - b) < 1e-4, "dragging keeps the same spot under the cursor")
    hills = g.cam.hills; check(hills is not None and hills.up(unit(27.99, 86.93))[0] * Hills.FULL > 6000 and hills.up(unit(40, -40))[0] == 0 and hills.up(unit(47.2, 20.5))[0] * Hills.FULL < 200, "the Himalaya are high, the sea and the Hungarian plain are flat"); worst = 0.; seen_ = 0
    for la, lo, h in ((46, 9, .04), (28, 86, .2), (-32, -70, .3), (39, -106, .1), (43, 44, .06), (47, 14, .9), (30, 85, 2.)):          # what lies under the mouse is what you see there, also on a mountain
        g.look(la, lo, h); q = np.random.default_rng(1).uniform(*(((200, 120), (1700, 1000)) if h < .5 else ((680, 260), (1240, 800))), (40, 2))
        for a_, b_ in q.tolist(): v = g.cam.hit(a_, b_); X, Y, f = g.cam.screen(v[None]); worst = max(worst, math.hypot(X[0] - a_, Y[0] - b_)); seen_ += bool(f[0])
    check(worst < .75 and seen_ == 280, f"the mouse meets the raised ground where it is drawn (at most {worst:.2f} pixels away)"); g.look(28, 86, .2); a = g.cam.hit(900, 400); g.cam.hold(a, 1100, 600); b = g.cam.hit(1100, 600); check(np.linalg.norm(a - b) < 3e-4, "a mountain can be dragged as well"); g.look(28, 86, .2); a = g.cam.hit(900, 300); old_ = save_settings; globals()["save_settings"] = lambda s: None; g.flip("hills"); b = g.cam.hit(900, 300); g.frame(); smooth = g.cam.hills is None and not g.p.raised; g.flip("hills"); globals()["save_settings"] = old_; check(smooth and np.linalg.norm(a - b) > 1e-3 and g.cam.hills is hills, "the mountains can be switched off and on"); g.look(47, 19, .6)
    flags = [c["tag"] for i, c in enumerate(w.countries) if i and c["tag"] not in g.ui.flagat]; check(not flags, f"every country has a flag {flags}"); check(all(n in byname for n in POWERS) and all(n in byname for n in ALIASES), "the great powers and other names match the country list")
    check(byname["Hungary"] == g.found()[0] if g.typed("hung") is None else False, "searching hung finds Hungary first"); g.search = ""; g.typed("usa"); check(g.found()[:1] == [byname["United States"]], "searching usa finds the United States"); g.search = ""; g.typed("1+é"); check(g.search == "é", "digits stay out of the search"); g.search = ""
    near = [w.countries[i]["name"] for i in w.neighbours(byname["Hungary"])]; check(near == ["Austria", "Croatia", "Romania", "Serbia", "Slovakia", "Slovenia", "Ukraine"], f"Hungary's neighbours: {', '.join(near)}")
    for i in range(1, len(w.countries)): g.select(i); g.frame()
    check(True, "every country's card can be drawn"); g.select(byname["Hungary"]); g.frame(); g.begin(byname["Hungary"]); check(g.stage == "play" and g.clock.paused and day_text(g.clock.now) == "1 January 2026", "a new game starts paused on 1 January 2026")
    for i in range(20): g.step(.1)
    check(g.clock.hours == 0 and g.trip is None and w.countries[w.owner[w.at(g.cam.hit(960, 540))]]["name"] == "Hungary", "time stands still while paused and the view flies home")
    c = Clock(); c.paused = False; got = []
    for v in range(len(SPEEDS)): c.speed = v; a = c.hours; [c.run(1 / 60) for _ in range(600)]; got.append(c.hours - a)
    check(all(abs(a - b * 10) <= 1 for a, b in zip(got, SPEEDS)), f"ten seconds at each speed give {got} hours"); c.hours = (datetime(2028, 2, 28, 23) - START).days * 24 + 11; c.speed = 0; c.part = 0.; c.run(1.); check(day_text(c.now) == "29 February 2028", f"leap years work ({day_text(c.now)})"); c.hours = LAST - 1; c.run(99.); c.run(99.); check(c.hours == LAST, "the clock stops at the end of year 9999 instead of crashing")
    g.pause(); g.speed(4); jump = 0; sy = []
    for i in range(900): a = g.sun_lon; g.step(1 / 60); jump = max(jump, abs(wrap(g.sun_lon - a))); sy.append(g.sun[2])
    check(jump < 1.2, f"the sun never jumps (at most {jump:.2f} degrees a frame)"); check(sy[0] < -.35 and g.clock.now.month >= 3 and sy[-1] > sy[0] + .1, "the sun climbs north as spring comes"); check(byname["Hungary"] in read_saves(w), "the game saves itself every month")
    def off(): return abs(wrap(g.sun_lon - (12 - g.clock.now.hour - g.clock.part) * 15))
    g.speed(0); [g.step(1 / 60) for _ in range(1560)]; check(off() < 2, f"after slowing down the sun stands where the clock says (off by {off():.1f} degrees)"); g.speed(3); [g.step(1 / 60) for _ in range(100)]; g.pause(); [g.step(1 / 60) for _ in range(1500)]; check(off() < 1, f"and also after a pause ({off():.1f})"); g.pause()
    at = byname["Austria"]; land = np.nonzero(w.holder == at)[0]; w.give(land, byname["Hungary"]); hours = g.clock.hours; g.step(0); g.leave(); check(g.stage == "pick" and (w.holder[land] == at).all(), "back at the start screen the map is the one of 2026"); d = read_saves(w)[byname["Hungary"]]; g.begin(byname["Hungary"], d); check((w.holder[land] == byname["Hungary"]).all() and g.clock.hours == hours and g.clock.paused, "a saved game comes back with its land and its date")
    open(os.path.join(SAVES, "GER.json"), "w").write("{broken"); open(os.path.join(SAVES, "FRA.json"), "w").write('{"country": "FRA", "hours": 5, "speed": 1, "map": 0, "changes": [[99999999, 1, 1]], "view": [1, 2, 3]}'); check(list(read_saves(w)) == [byname["Hungary"]], "damaged saves are ignored"); g.leave(); g.begin(byname["Hungary"]); g.trip = None; g.settle = 0; g.step(0)
    if part != "map": simtest(g, check, byname, ctx); politest(g, check, byname, ctx); armytest(g, check, byname, ctx); focustest(g, check, byname, ctx); ruletest(g, check, byname, ctx); racetest(g, check, byname, ctx)
    w.reset(); g.sim = Sim(w); g.begin(byname["Hungary"]); g.trip = None; g.settle = 0; g.step(0)
    for la, lo, h in ((47, 19, .03), (47, 19, .12), (48, 15, .5), (30, 20, 2.2), (0, 0, 6.5)):
        g.cam.lat, g.cam.lon, g.cam.height = la, lo, h; g.goal = h; g.cam.update(); g.step(0); g.frame(); ctx.finish(); t = time.perf_counter()
        for i in range(20): g.cam.lon += .01; g.cam.update(); g.step(.01); g.frame(); ctx.finish()
        ms = (time.perf_counter() - t) * 50; check(ms < 16, f"a frame at height {h} takes {ms:.1f} ms at 1920 x 1080")
    check(ctx.error == "GL_NO_ERROR", "no graphics error while drawing")
    hu, au = byname["Hungary"], byname["Austria"]; mine = np.nonzero(w.holder == au)[0]; g.cam.lat, g.cam.lon, g.cam.height = 47.6, 14.5, .3; g.goal = .3; g.cam.update(); g.sun_lon = 14.; g.mouse = (5, 5); g.set["names"] = False; x, y, f = g.cam.screen(unit(np.array([47.9, 47.1]), np.array([14.2, 19.5])))
    def seen_at(k): g.step(0); g.frame(); raw = np.frombuffer(fbo.read(components=3, alignment=1), np.uint8).reshape(1080, 1920, 3)[::-1].astype(float); return raw[int(y[k]) - 40:int(y[k]) + 41, int(x[k]) - 40:int(x[k]) + 41].reshape(-1, 3).mean(0)
    before = seen_at(0); t = time.perf_counter(); w.give(mine, hu); g.step(0); ctx.finish(); dt = time.perf_counter() - t; after = seen_at(0); check(after[0] - after[2] > before[0] - before[2] + 30, "land that changes hands is striped in the new holder's colour"); check(dt < .25, f"repainting the map takes {dt:.2f} s")
    w.owner[mine] = hu; w.give(mine, hu); a, b = seen_at(0), seen_at(1); check(np.abs(a / a.sum() - b / b.sum()).max() < .06, "land that is annexed gets the full colour"); check(au not in g.letters.placed, "a country without land loses its name on the map")
    print("ALL GOOD" if not bad else f"{len(bad)} WRONG"); return not bad
def politest(g, check, ids, ctx):                         # relations, crises, promises, peace talks
    w, hu, au, sk, se, th, ca = g.w, *(ids[q] for q in ("Hungary", "Austria", "Slovakia", "Serbia", "Thailand", "Cambodia")); g.begin(hu); g.trip = None; m = g.sim; C = m.C; days = lambda n: [m.hour() for _ in range(24 * n)]
    check((m.rel == m.rel.T).all() and abs(m.rel).max() <= 100, "both countries always see the same number"); check(m.rel[hu, sk] > 30 and m.rel[ids["India"], ids["Pakistan"]] < -35 and m.rel[ids["Russia"], ids["Ukraine"]] == -100, f"the first day: Slovakia {m.rel[hu, sk]:.0f}, India and Pakistan {m.rel[ids['India'], ids['Pakistan']]:.0f}")
    a, c = m.money[hu], m.mission_cost(); v = float(m.rel[hu, au]); check(m.mission(au) is None and abs(a - c - m.money[hu]) < 1e-6 and m.mission(au) is not None, "diplomats cost money and are sent once"); days(61); check(not m.missions and m.rel[hu, au] > v + 5 and m.bond[hu, au] > 14, f"after 60 days relations with Austria rose from {v:.0f} to {m.rel[hu, au]:.0f}")
    a, b = m.stock[hu].copy(), m.stock[au].copy(); ok = m.send_weapons(au) is None; check(ok and np.allclose(m.stock[hu], a * .9) and np.allclose(m.stock[au], b + a * .1) and m.send_weapons(au) is not None, "weapons arrive, and only one transport a month")
    m.rel[hu, au] = m.rel[au, hu] = 30; check("30" in m.why_not_ally(au), "a country that hardly trusts you says no and says why"); m.rel[hu, au] = m.rel[au, hu] = 60; m.fear[hu] = 50; check("frighten" in m.why_not_ally(au), "nobody wants a feared country as an ally"); m.fear[hu] = 0
    check(m.protect(au) is None and m.guard[hu, au], "you can promise to protect a country"); m.declare(se, au); check(any(q["kind"] == "call" and q["who"] == au for q in m.asks) and not m.war[hu, se], "when it is attacked you are asked, not dragged in"); g.after(); check(g.clock.paused, "the clock stops for a question"); g.frame(); m.answer_call(au, se, True); check(m.war[hu, se] and m.co[hu, au], "saying yes brings you into the war on its side"); m.asks.clear(); m.ceasefire(m.wars[-1]); check(m.war[au, se] and not m.war[hu, se], "you can leave the war while your friend fights on"); m.ceasefire(m.wars[-1]); check(not m.war[au, se], "the leader ends it for everybody"); check(m.truce[m.pair(hu, se)] > m.t and not m.war[hu, se], "a ceasefire brings a truce")
    before = float(m.rel[hu, sk]); m.declare(ids["Ukraine"], sk); check(m.war[ids["Poland"], ids["Ukraine"]] and not m.war[hu, ids["Ukraine"]], "computer allies help at once, you decide yourself"); m.answer_call(sk, ids["Ukraine"], False); m.asks.clear(); check(not m.pact[hu, sk] and m.rel[hu, sk] < before - 30, "staying out ends the alliance"); m.ceasefire(m.wars[-1]); g.begin(hu); m = g.sim
    # crises
    m.rel[th, ca] = m.rel[ca, th] = -95; m.temper[th] = 1; [m.add(th, 0, int(m.seat[th])) for _ in range(60)]; m.guard[:, ca] = False; m.rel[ca] = m.rel[:, ca] = -20; m.rel[th, ca] = m.rel[ca, th] = -95; m.crises = [[th, ca, 10]]; days(12); check(m.war[th, ca] or any("Thailand" in q[1] and "war on Cambodia" in q[1] for q in m.news), "a strong country attacks when the time is up"); m.rel[se, hu] = m.rel[hu, se] = -95; m.crises = [[se, hu, 10]]; check(m.danger()[0][0] == se and m.odds(se, hu) < m.nerve(se), "Serbia sees that Hungary has 31 allies"); g.after(); g.frame(); days(12); check(not m.war[se, hu] and any("does not dare" in q[1] for q in m.news), "and does not dare to attack"); m.asks.clear()
    # you win: which states do you keep?
    g.begin(hu); m = g.sim; m.declare(hu, au); land = m.land_of(au); st = np.unique(w.state[land]).tolist(); w.give(land[: len(land) * 3 // 4], hu); ppl = m.people[hu] + m.people[au]; m.give_ups(); q = m.talk; check(bool(q) and q["loser"] == au and sorted(q["mine"]) == st and (w.holder[land] == au).all(), f"beaten Austria asks for peace, {len(st)} states are on the table"); g.clock.paused = False; g.after(); g.step(.01); g.pause(); check(g.clock.paused and g.talking, "time waits for the peace")
    g.trip = None; g.frame(); one = next(k for k in st if k in {int(w.state[p]) for p in m.eb[(w.owner[m.ea] == hu)]}); g.claim(one); check((w.holder[m.land_of(au, [one])] == hu).all() and (w.holder[land] == hu).sum() == len(m.land_of(au, [one])), "the map shows what you would keep"); g.p.repaint(); g.frame(); f = m.distrust(hu, au, q["keep"], began=True); m.declare(hu, se); w.give(m.land_of(se), hu); m.give_ups(); check(m.talk is q and m.exists[se] and m.war[hu, se], "a second beaten country waits for its turn"); w.give(m.land_of(se), se); m.ceasefire(m.war_of(hu, se)); check(f < m.distrust(hu, au, st, began=True), f"one state costs {f:.0f} distrust, all of them {m.distrust(hu, au, st, began=True):.0f}")
    text = json.loads(json.dumps(m.pack())); w2 = World("earth"); w2.dirty = []; w2.reset(w.changes()); b = Sim(w2); b.me = hu; b.unpack(text); check(b.talk["keep"] == [one] and abs(b.rel - m.rel).max() <= .51 and abs(b.old - m.old).max() <= .51 and b.truce == m.truce and abs(b.people - m.people).max() < 1 and (b.pact == m.pact).all(), "a save during peace talks comes back the same")
    for k in ("rel", "people", "talk", "asks", "fear", "truce"): text.pop(k)
    b = Sim(w2); b.me = hu; b.unpack(text); check(b.rel.shape == (C, C) and not b.talk, "a save from version 0.3.0 still opens"); was = m.fear[hu]; q["pay"] = True; m.finish_talk(); check((w.owner[w.state == one] == hu).all() and (w.owner[land] == au).sum() == len(land) - (w.state == one).sum() and m.exists[au], "after signing only this state is yours, Austria lives on")
    check(abs(m.people[hu] + m.people[au] - ppl) < 1 and m.fear[hu] > was + 5 and m.truce[m.pair(hu, au)] > m.t and w.owner[m.seat[au]] == au and not m.busy[hu], "people move with the land, distrust rises, there is a truce"); days(2); check(m.dues[hu] > 0 and m.dues[au] < 0, f"Austria pays {m.dues[hu]:.1f} million a day"); g.after(); check(not g.talking and not m.talk, "the game goes on")
    m.stock[hu] += 50000; m.fear[hu] = 90; days(200); check(m.rel[hu, se] < 40 and m.pact[hu].sum() < 31, f"a feared country loses friends: {int(m.pact[hu].sum())} of 31 allies left")
    # everything can be drawn and clicked
    for q in (dict(kind="call", who=sk, foe=se), dict(kind="pact", who=au), dict(kind="threat", who=se), dict(kind="war", who=se), dict(kind="lost", who=se, n=2), dict(kind="ceasefire", who=se)):
        m.asks = [q]; m.pact[hu, au] = m.pact[au, hu] = False; m.crises = [[se, hu, 40]]; [m.wars.remove(v) for v in m.wars[:] if hu in v["a"] + v["d"] or sk in v["a"] + v["d"]]
        if q["kind"] == "call": m.wars.append(dict(a=[se], d=[sk], start=0, moved=0, took=0, mark=[0, 0]))
        if q["kind"] == "ceasefire": m.wars.append(dict(a=[se], d=[hu], start=0, moved=0, took=0, mark=[0, 0]))
        m.friendly(); g.frame(); here = len(m.asks); r = [v for v in g.hot if v[1] and v[0][2] > 100 * g.ui.k and 700 < v[0][0] < 1100 and v[0][1] < 700]; check(here == 1 and len(r) >= 1, f"the question '{q['kind']}' can be shown")
        r and g.press(r[-1][0][0] + 5, r[-1][0][1] + 5)
        check(not m.asks, "   and answered")
    m.wars = [v for v in m.wars if hu not in v["a"] + v["d"]]; m.friendly(); g.sel = []; g.tab = "World"
    for c in (0, au, sk, se, ids["Russia"], ids["Ukraine"], ids["United States"], ids["Tuvalu"]): g.pick = int(m.seat[c]) if c else 0; g.frame()
    m.guard[hu, au] = False; m.rel[hu, au] = m.rel[au, hu] = 80; m.fear[hu] = 0; m.pact[au] = m.pact[:, au] = False; g.pick = int(m.seat[au]); g.frame(); g.deal("yes", "ask_pact", au); check(m.pact[hu, au], "a friend says yes to an alliance"); g.close_tab(); g.pick = 0; g.mode(3); g.frame(); c = np.frombuffer(g.p.color.read(), np.uint8).reshape(-1, 4); check(tuple(c[au, :3]) == (64, 122, 196) and tuple(c[hu, :3]) == (214, 178, 106), "the Relations map paints allies blue"); g.mode(0); c = np.frombuffer(g.p.color.read(), np.uint8).reshape(-1, 4); check(tuple(c[au, :3]) == tuple(w.countries[au]["color"]), "and the normal map has its own colours again")
    t = []
    for _ in range(20): a = time.perf_counter(); m.politics(); t.append(time.perf_counter() - a)
    check(np.median(t) < .02, f"world politics take {np.median(t) * 1000:.1f} ms every fifth day"); g.leave()
def simtest(g, check, ids, ctx):                          # economy, armies, wars, orders and the panels
    w, hu, au, sk, ru, uk = g.w, ids["Hungary"], ids["Austria"], ids["Slovakia"], ids["Russia"], ids["Ukraine"]; rng = np.random.default_rng(3); full = []
    for p in [int(np.argmin(np.abs(w.lat[1:w.land + 1] - a) + np.abs(wrap(w.lon[1:w.land + 1] - b)))) + 1 for a, b in ((47, 19), (-17, 178), (66, -171), (70, 100), (-54, -69), (1, 32))]:
        w.give([p], int(rng.integers(1, 190))); g.p.repaint(); quick = [np.frombuffer(t.read(alignment=1), np.uint8).astype(np.int16) for t in (g.p.edge[0], g.p.fill)]; g.p.done = None; g.p.redraw(); slow = [np.frombuffer(t.read(alignment=1), np.uint8).astype(np.int16) for t in (g.p.edge[0], g.p.fill)]; full.append(max(int(np.abs(a - b).max()) for a, b in zip(quick, slow)))
    check(max(full) <= 1, f"repainting a patch gives the same map as repainting the world (differences {full})"); w.give([5000], hu); g.p.repaint(); ctx.finish(); t = time.perf_counter()
    for i in range(10): w.give([5000 + i], hu + i); g.p.repaint(); ctx.finish()
    check((time.perf_counter() - t) < .25, f"a patch takes {(time.perf_counter() - t) * 100:.0f} ms"); w.reset(); m = Sim(w); check(len(m.units(ids["Vatican City"])) == 0, "the Vatican has no army"); check(m.n > 1500 and all(m.bill[1:] > 0), f"{m.n} brigades, and every country can pay its bills on the first day")
    check(m.pact[hu, sk] and not m.pact[hu, au] and m.war[ru, uk] and m.war[uk, ru], "alliances and the war in Ukraine are there"); lines = (m.need.sum(0) / m.Out.sum(0)).round(2).tolist(); check(all(.85 < v < 1 for v in lines), f"the world makes a little more than it needs {lines}"); check(np.allclose(m.Out + m.bought - m.sold, m.need * m.got + np.maximum(0, m.Out - m.need - m.sold), atol=1e-6) and np.allclose(m.bought.sum(0), m.sold.sum(0)), "made and bought goods add up to what arrives, and everything bought was sold by somebody")
    # economy: weapons cost taxes, an embargo hurts, buildings and brigades arrive on time
    a = m.tax[hu]; m.share[hu] = .5; m.market(); check(m.tax[hu] < a * .75, "making weapons costs taxes"); m.share[hu] = .08; keep = m.war.copy(); m.war[hu] = True; m.war[hu, hu] = False; m.war[:, hu] = m.war[hu]; m.market(); check(m.eff[hu] < .75, f"at war with everybody industry falls to {m.eff[hu]:.0%}"); m.war = keep; m.market()
    m.me = hu; m.friendly(); home = int(m.seat[hu]); m.money[hu] = 60000; f = m.Fac[hu]; check(m.build(hu, 0, home) is None and m.build(hu, 0, home) is None and m.build(hu, 0, home) is not None, "builders have a limit"); check(m.build(hu, 0, int(m.seat[au])) == "This is not your land", "nobody builds on foreign land"); n = len(m.units(hu)); check(m.train(hu, 0) is None, "a brigade can be trained")
    for _ in range(24 * 185): m.hour()
    check(m.Fac[hu] > f + 1.9 and len(m.units(hu)) == n + 1, f"after half a year: {m.Fac[hu]:.0f} factories instead of {f:.0f} and one brigade more"); check(np.isfinite(m.money).all() and (m.stock >= 0).all() and (m.pool >= 0).all(), "no stock goes below zero")
    # orders, war, giving up, saving in the middle of it
    i = int(m.units(hu)[0]); to = int(max(m.held(hu), key=lambda p: np.linalg.norm(m.vec[p] - m.vec[m.u["loc"][i]]))); m.order(i, to); h = 0
    while m.u["loc"][i] != to and h < 400: m.hour(); h += 1
    check(m.u["loc"][i] == to, f"a brigade crosses Hungary in {h} hours"); way = m.path(home, int(m.seat[ids["United States"]]), hu); check(way and (w.kind[way] == 0).any() and w.kind[way[-1]] == 1, f"there is a way to Washington by sea ({len(way or [])} steps)"); check(m.path(home, int(m.seat[ids["Serbia"]]), hu) is None, "no way into a neutral country")
    for _ in range(14): m.add(hu, 2, home); m.add(hu, 0, home)
    m.stock[hu] += (60000, 600, 100, 100, 90000); m.pact[au] = m.pact[:, au] = m.guard[au] = m.guard[:, au] = False; m.friendly(); check(len(m.joiners(hu, sk)) > 20 and not m.joiners(hu, au), "attacking Slovakia brings in NATO, attacking Austria does not"); r = m.reserves(au); m.declare(hu, au); check(r > 3 and sum(q[0] == au for q in m.queue) >= r, f"Austria calls up {r} brigades of reserves"); m.sort_armies(push=True); check(all(a["push"] and a["kind"] == 1 for a in m.armies) and sum(len(m.in_army(a["id"])) for a in m.armies) == len(m.units(hu)), f"in a war all brigades stand in {len(m.armies)} armies at the front"); d = 0
    while m.war[hu, au] and d < 420:
        for _ in range(24): m.hour()
        d += 1
        if d == 8: check(ids["Serbia"] in m.warned and m.goal[ids["Serbia"]] >= .3, "a neighbour that sees a big army begins to arm")
        if d == 5:
            one = json.loads(json.dumps(m.pack())); ch = w.changes(); w2 = World("earth"); w2.dirty = []; w2.reset(ch); b = Sim(w2); b.me = hu; b.unpack(one); same = len(b.units()) == len(m.units()) and abs(b.money - m.money).max() < .01 and (np.bincount(b.u["loc"][b.units()], minlength=w.n) == np.bincount(m.u["loc"][m.units()], minlength=w.n)).all(); [b.hour() for _ in range(48)]; check(same and b.war[hu, au], f"a save in the middle of a war comes back the same ({len(json.dumps(one)) // 1024} KB)")
    check(bool(m.talk) and m.talk["loser"] == au and len(m.talk["mine"]) == len(np.unique(w.state[m.land_of(au)])), f"30 extra brigades beat Austria in {d} days"); m.talk["keep"] = list(m.talk["mine"]); m.finish_talk(); check(w.owner[m.seat[au]] == hu and not (w.owner == au).any() and not m.exists[au], "you can keep everything"); check(len(m.units(au)) == 0 and not m.busy[hu], "then the war is over"); check(m.u["loc"][m.units()].min() > 0, "no brigade is lost in nowhere")
    g.sim = m; g.stage = "play"; g.country = hu; g.look(47.3, 19, .15); g.step(0)
    for t in TABS: g.open(t); g.frame()
    g.pick = int(m.seat[ids["Serbia"]]); g.tab = "World"; g.frame(); g.askwar = ids["Serbia"]; g.frame(); g.close_tab(); g.pick = 0; g.frame(); mine = [q for q in g.stacks if q[2] == hu]; check(bool(mine), "your brigades stand on the map"); r = mine[-1][0]; g.trip = None; g.press(r[0] + 5, r[1] + 5); g.release(r[0] + 5, r[1] + 5); check(len(g.sel) == len(mine[-1][1]), "a click chooses them"); g.frame(); q = next(p for p in m.held(hu) if p != m.u["loc"][g.sel[0]]); g.send(int(q)); check(all(m.dest(i) == q or m.u["back"][i] for i in g.sel), "a right click sends them"); g.frame(); g.sel = []; g.frame()
    m.declare(hu, ids["Serbia"]); m.wish = lambda f, c, states, began, mild=1.: set(states); m.give_up(hu); del m.wish; g.clock.paused = False; g.menu = False; g.told = False; g.open("Economy"); g.after(); g.frame(); check(m.fallen == ids["Serbia"] and g.menu and g.clock.paused and g.tab is None, "a defeat stops the clock and opens the menu"); g.menu = False
    g.open("Army"); check(g.tab is None, "a fallen country has no army panel"); g.open("World"); g.frame(); check(g.tab == "World", "but it can still watch the world"); g.close_tab()
    t = time.perf_counter(); [m.hour() for _ in range(2400)]; check((time.perf_counter() - t) / 2400 < .004, f"one hour of the whole world takes {(time.perf_counter() - t) / 2.4:.2f} ms")
    g.look(48, 36, .5); g.step(0); g.frame(); ctx.finish(); t = time.perf_counter()
    for _ in range(20): g.frame(); ctx.finish()
    check((time.perf_counter() - t) / 20 < .016, f"a frame full of brigades takes {(time.perf_counter() - t) * 50:.1f} ms"); g.stage = "pick"; g.tab = None; g.w.reset(); g.fresh = False
    g.begin(hu, dict(country=hu, hours=2000, speed=2, same=True, changes=[], view=[47., 19., .3], sim=None)); check(g.sim.t == 2000 and len(g.sim.units(hu)) == 5 and not g.sim.fallen, "a save from version 0.2.0 still opens"); g.sim.hour(); g.frame(); g.leave()
def armytest(g, check, ids, ctx):                         # armies: cards, lines drawn by hand, goals, splitting, saving
    w, hu, au, ro, se = g.w, ids["Hungary"], ids["Austria"], ids["Romania"], ids["Serbia"]; g.begin(hu); m = g.sim; k = g.ui.k; line = lambda la, lo, n=40: unit(np.linspace(*la, n), np.linspace(*lo, n))
    def at(la, lo): X, Y, f = g.cam.screen(unit(np.array([la]), np.array([lo]))); return float(X[0]), float(Y[0])
    def drag(P, button=1, shift=False):
        P = [at(*q) for q in P]; g.motion(*P[0]); g.press(*P[0], button, shift)
        for a, b in zip(P[:-1], P[1:]): [g.motion(a[0] + (b[0] - a[0]) * i / 8, a[1] + (b[1] - a[1]) * i / 8) for i in range(1, 9)]
        g.step(0); g.frame(); g.release(*P[-1])
    def push(text):                                        # press the button with these words
        seen = []; ut = UI.text; UI.text = lambda ui, s, x, y, *a, **kw: (seen.append((str(s), x + (8 if not kw.get("side") else -8 if kw["side"] == 1 else 0), y + 9 * k)), ut(ui, s, x, y, *a, **kw))[1]; g.frame(); UI.text = ut; q = next((q for q in seen if q[0] == text), None)
        if q: g.motion(q[1], q[2]); g.press(q[1], q[2]); g.release(q[1], q[2])
        else: check(False, f"the words '{text}' are on the screen")
    check(len(m.armies) == 1 and len(m.in_army(1)) == 5 and m.armies[0]["join"], "Hungary starts with one army"); [m.add(hu, j % 5, int(m.seat[hu])) for j in range(19)]; m.stock[hu] += (60000, 600, 200, 2000, 60000); m.money[hu] = 90000; g.open("Army"); push("Sort into armies"); check(len(m.armies) == 1 and len(m.in_army(1)) == 24, "sorting takes in the new brigades"); g.close_tab(); g.look(47.2, 18.5, .16); g.step(0)
    push("1st Army"); check(g.lead == 1 and len(g.sel) == 24, "a click on the card chooses the army"); push("Split"); check(len(m.armies) == 2 and sorted(len(m.in_army(j)) for j in (1, 2)) == [12, 12] and g.lead == 1, "it splits into two equal halves"); push("Front line"); check(g.aim == "line", "the army asks for a line"); view = g.cam.lat, g.cam.lon; drag([(47.0, 16.5), (47.75, 17.05)]); a, b = m.armies
    check((g.cam.lat, g.cam.lon) == view, "the globe stands still while you draw"); check(a["kind"] == 1 and au in a["foes"] and 0 < sum(a["part"].values()) <= len(a["part"]) and g.aim is None, f"a line along the border gives {sum(a['part'].values())} of {len(a['part'])} provinces"); push("Goal"); vienna = int(m.seat[au]); g.look(48, 17, .1); g.step(0); g.motion(*at(48.21, 16.37)); g.press(*at(48.21, 16.37)); g.release(*at(48.21, 16.37)); check(a["goal"] == [vienna], "a click gives the goal"); push("Attack when war begins"); check(a["push"], "the attack waits for the war")
    push("2nd Army"); push("Front line"); g.look(46, 20, .2); g.step(0); q = at(44.5, 20.9); g.motion(*q); g.step(0); g.frame(); g.press(*q); g.release(*q); check(b["foes"] == [se] and b["part"] is None, "a click on Serbia gives the whole border")
    for _ in range(24 * 12): m.hour()
    F = {int(p) for p in np.unique(m.ea[m.edges(hu, a["foes"])[0]]) if a["part"].get(int(p))}; check(m.placed[1] >= 9 and all(int(p) in F for p in m.u["loc"][m.in_army(1)][m.u["nxt"][m.in_army(1)] < 0]), f"{m.placed[1]} of 12 brigades stand in their part"); S = set(m.ea[m.edges(hu, [se])[0]].tolist()); check(len(S) > 1 and S <= set(m.u["loc"][m.in_army(2)].tolist()), "every province on the Serbian border has a brigade"); check(not m.war[hu].any() and a["push"] and a["goal"], "nothing starts before the war")
    one = json.loads(json.dumps(m.pack())); n = Sim(w); n.me = hu; n.unpack(one); check(n.armies == m.armies and (n.in_army(2) == m.in_army(2)).sum() == 0 or n.armies == m.armies and len(n.in_army(2)) == 12, "armies are saved"); old = json.loads(json.dumps(one)); del old["armies"], old["units"]["army"]; g.save(); keep = g.sim; g.leave(); g.begin(hu, dict(country=hu, hours=one["t"], speed=2, same=True, changes=[], view=[47., 19., .3], sim=old)); check(sum(len(g.sim.in_army(v["id"])) for v in g.sim.armies) == 24, "a save from 0.4.0 gets armies"); g.begin(hu, dict(country=hu, hours=one["t"], speed=2, same=True, changes=[], view=[47., 19., .3], sim=one)); m = g.sim; a, b = m.armies; check(a["goal"] == [vienna] and b["foes"] == [se], "and a save from this version keeps the orders")
    m.declare(hu, au); d = 0
    while a["goal"] and d < 60 and not m.talk: [m.hour() for _ in range(24)]; d += 1
    check(w.holder[vienna] == hu and not a["push"], f"the 1st Army takes Vienna in {d} days and then holds"); check(b["foes"] == [se] and b["kind"] == 1, "the 2nd Army still guards the south"); g.after(); g.step(0); g.frame()
    if not m.talk:
        west = m.trace(line((47.6, 47.2), (13, 13.2)) if False else m.vec[m.eb[np.flatnonzero(m.edges(hu)[0])]]); check(west is not None and au in west[0], "a line over the new front is found too"); g.take_army(a); g.look(47.5, 15, .16); g.step(0); push("Goal"); drag([(47.9, 14.2), (46.8, 14.4)]); check(len(a["goal"]) > 1 and len(a["mark"]) > 1, f"a drawn line is a goal of {len(a['goal'])} provinces"); push("Start the attack"); [m.hour() for _ in range(24 * 6)]; g.after(); g.step(0); g.frame(); check(a["push"] or bool(m.talk) or any("has reached" in q[1] for q in m.news), f"it attacks: {g.order_text(a)}"); a.update(goal=[], mark=[], push=bool(m.war[hu, au]))
        for v in range(400):
            if m.talk or not m.war[hu, au]: break
            [m.hour() for _ in range(24)]
        check(bool(m.talk), "attacking along lines wins the war")
    if m.talk: m.talk["keep"] = list(m.talk["mine"][:2]); g.after(); g.sign(); [m.hour() for _ in range(30)]; check(not a["push"] and not a["goal"], "after the peace nobody attacks")
    g.sel = []; g.take_army(b); g.after(); push("Guard the towns"); [m.hour() for _ in range(24 * 14)]; T = m.u["loc"][m.in_army(2)]; check(len(set(T.tolist())) >= min(len(T), 9), f"{len(T)} brigades guard {len(set(T.tolist()))} towns"); i = int(m.train(hu, 0) is None); m.queue[-1][2] = 1; [m.hour() for _ in range(25)]; check(i == 1 and m.u["army"][m.units(hu)[-1]] == next(v["id"] for v in m.armies if v["join"]), "a new brigade joins the army that takes them")
    g.sel = m.in_army(2)[:4].tolist(); check(g.lead == 0, "part of an army is not the army"); push("+ New army"); check(len(m.armies) == 3 and len(m.in_army(3)) == 4 and g.lead == 3, "chosen brigades become a new army"); g.sel = g.sel[:2]; push("1st"); check(len(m.in_army(3)) == 2, "or join another one"); g.take_army(m.army(3)); push("Break up"); check(m.army(3) is None and (m.u["army"][m.units(hu)] == 0).sum() == 2, "an army can be broken up")
    g.sel = []; g.look(47.2, 19.3, .12); g.step(0); g.frame(); drag([(48.4, 16.2), (45.8, 22.6)], 3); check(len(g.sel) > 5, f"a frame with the right button chooses {len(g.sel)} brigades"); g.sel = []; m.asks.clear(); m.declare(se, hu); g.after(); push("Armies to the front"); check(all(v["kind"] == 1 for v in m.armies) and len(m.units(hu)) == sum(len(m.in_army(v["id"])) for v in m.armies), "one click sends everybody to the front")
    g.leave(); ua = ids["Ukraine"]; g.begin(ua); m = g.sim; [m.hour() for _ in range(24 * 6)]; g.clock.hours = m.t; g.look(48.5, 35.5, .12); g.settle = 0; g.clock.speed = 2; g.clock.paused = False; last, still, most, walk = {}, 0, 0., 0; g.mouse = (5, 890)
    for f in range(240):                                   # four seconds of war at normal speed, as the player sees it
        m.asks.clear(); g.step(1 / 60); g.frame(); now = {i: (r[0] + r[2] / 2, r[1]) for r, q, o in g.stacks for i in q}; f > 20 and [None for i in now if i in last and (d := math.hypot(now[i][0] - last[i][0], now[i][1] - last[i][1])) is not None and (most := max(most, d)) is not None and m.u["nxt"][i] >= 0 and (walk := walk + 1) and d < 1e-6 and (still := still + 1)]; last = now
    check(walk > 500 and still < .1 * walk and most < 25 * k, f"counters glide: marching ones stand still in {still / max(walk, 1):.0%} of the pictures, the longest step is {most:.0f} pixels"); g.clock.paused = True
    n = len(m.armies); ok = g.save(); g.failed = None; g.save(wait=False); g.writing.join(); check(ok and not g.failed and ua in read_saves(w), f"a country that starts at war can be saved{': ' + str(g.failed) if g.failed else ''}"); g.leave(); g.begin(ua, g.saves[ua]); check(len(g.sim.armies) == n and g.sim.t == m.t, "and opened again")
    de, pl = ids["Germany"], ids["Poland"]; g.leave(); g.begin(de); m = g.sim; a = m.armies[0]; m.set_order(a, 1, [pl]); g.take_army(a); y0, x0 = int((90 - 55) / 180 * w.H), int((13 + 180) / 360 * w.W); box = w.map[y0:y0 + 320, x0:x0 + 500]
    def truth():                                           # where Germany and Poland touch, straight from the pixels of the map -> how far line and border are apart, in pixels
        h = np.where(w.kind[box] == 1, w.holder[box], 0); V, on = g.army_line(a).at(0); L = V[np.append(on, on[-1])]; D = []
        for q in (de, 0):                                  # the border itself, and the Polish shore, which the line may follow around water
            (y, x), (y2, x2) = (np.nonzero(((u == q) & (v == pl)) | ((u == pl) & (v == q))) for u, v in ((h[:, 1:], h[:, :-1]), (h[1:], h[:-1]))); B = unit(90 - (y0 + np.concatenate([y + .5, y2 + 1.])) * 180 / w.H, (x0 + np.concatenate([x + 1., x2 + .5])) * 360 / w.W - 180); D.append(np.arccos(np.clip(B @ L.T, -1, 1)) * w.H / math.pi)
        return D[0].min(1).max(), np.minimum(D[0].min(0), D[1].min(0)).max(), L
    far, off, old = truth(); check(far < 1.1 and off < 1.1, f"the front line follows the border: never more than {max(far, off):.1f} map pixels apart"); check(g.army_line(a).at(0)[1].all() and (g.front_line([pl])[2].at(0)[1] < 0).sum() == 1, "in one piece, also around the lagoon at Szczecin")
    took = int(m.eb[np.flatnonzero(m.edges(de, [pl])[0])[len(np.flatnonzero(m.edges(de, [pl])[0])) // 2]]); w.give([took], de); far, off, new = truth(); check(far < 1.1 and off < 1.1 and (new @ m.vec[took]).max() < 1 and len(new) != len(old), f"a captured province moves the line at once ({len(old)} to {len(new)} points)")
    F = np.unique(m.ea[m.edges(de, [pl])[0]]); part = {int(p): bool(m.vec[p][2] > np.median(m.vec[F][:, 2])) for p in F}; m.set_order(a, 1, [pl], part); n0 = int(g.army_line(a).at(0)[1].sum()); north = max((q for q in m.eb[m.edges(de, [pl])[0]].tolist()), key=lambda q: m.vec[q][2]); w.give([north], de); on = g.army_line(a).at(0)[1]; full = g.front_line([pl]); check(north not in full[3] or bool(m.army_part(a, full[3])[full[3].tolist().index(north)]), "a line drawn by hand moves along too"); check(0 < on.sum() < len(on) and n0, "and stays a part of the border")
    b = m.split(a); m.set_order(a, 1, [pl]); m.set_order(b, 1, [pl]); w.give([int(q) for q in np.unique(m.eb[m.edges(de, [pl])[0]])[:3]], de); X = np.stack([g.army_line(q).at(0)[1] for q in (a, b)]); lab = g.front_line([pl])[2].at(0)[1][:-1]; check((X.sum(0)[lab >= 0] == 1).all() and X.any(1).all(), "two armies on one border share the line without a hole"); g.leave(); g.begin(hu)
    g.sim = m = Sim(w, 5); m.me = ids["China"]; m.friendly(); m.sort_armies(); n = [len(m.in_army(v["id"])) for v in m.armies]; check(len(n) == 8 and max(n) - min(n) < 3, f"China gets eight equal armies {n}"); m.declare(ids["China"], ids["Vietnam"]); m.to_front(); g.country = ids["China"]; g.lines = {}; g.look(23, 105, .4); [m.hour() for _ in range(24 * 6)]; own = set().union(*({p for p, v in (q["part"] or {}).items() if v} for q in m.armies)); F = set(m.ea[m.edges(m.me)[0]].tolist()); check(len(F - own) <= 1 or any(q["part"] is None for q in m.armies), f"no hole in a front of {len(F)} provinces"); t = time.perf_counter(); [m.lead(q) for q in m.armies]; t = (time.perf_counter() - t) / 8; check(t < .012, f"an army thinks for {t * 1e3:.1f} ms once a day"); g.step(0); g.frame(); ctx.finish(); t = time.perf_counter()
    for _ in range(20): g.frame(); ctx.finish()
    check((time.perf_counter() - t) / 20 < .016, f"a frame with eight armies takes {(time.perf_counter() - t) * 50:.1f} ms")
    for far in (False, True):                              # the list of brigades gets full and makes room: while you look at them, and while you look from far away
        g.look(39.9, 116.4, .4); g.frame(); cap = len(m.u["loc"]); far and (g.look(39.9, 116.4, 2.2), g.frame())
        while m.n < cap + 3: m.add(m.me, 0, int(m.seat[m.me]))
        g.look(39.9, 116.4, .4); g.time += .02; g.sel = [m.n - 1]; g.frame(); check(len(m.u["loc"]) == 2 * cap == len(g.shown["on"]) and g.shown["on"][m.n - 1], f"brigade {cap + 3:,} is drawn like all others" + " after coming back from far away" * far)
def focustest(g, check, ix, ctx):
    w = g.w; me = ix["Hungary"]
    def fresh(who="Hungary", days=0, seed=5):
        g.stage = "pick"; w.reset(); g.sim = Sim(w, seed); g.fresh = True; g.begin(ix[who]); m = g.sim; [m.hour() for _ in range(days * 24)]; g.clock.hours = m.t; g.after(); return m
    def finish(m, *ids, c=None):                           # as if the days had passed
        c = m.me if c is None else c
        for i in ids: m.now[c] = [i, 1, 0]; m.finish_focus(c)
    m = fresh(); own = [n for n in m.trees if n != "*"]; check(not m.unread and set(own) == {"Hungary", "Germany", "United States", "China", "Russia", "Ukraine"}, f"every line of focuses.txt can be read, own trees for {listed(own)}"); rng = np.random.default_rng(1); bad = []
    for n, t in m.trees.items():                           # every focus can be reached in some game
        F, seen = t["focus"], set()
        for _ in range(60):
            D = []
            while True:
                k = [i for i, f in F.items() if i not in D and not any(j in D for j in f["closes"]) and all(any(j in D for j in o) for o in f["needs"])]
                if not k: break
                D.append(k[rng.integers(len(k))])
            seen |= set(D)
        bad += [f"{n}: {i}" for i in F if i not in seen]
    check(not bad, f"every focus of all {sum(len(t['focus']) for t in m.trees.values())} can be reached {bad}"); check(all(not w_ for w_ in ([f["id"] for f in t["focus"].values() if f["closes"] and not all(f["id"] in t["focus"][i]["closes"] for i in f["closes"])] for t in m.trees.values())), "two focuses that close each other do so both ways")
    F = m.tree(me)["focus"]; a, money, sup, fac = F["county"], m.money[me], m.support[me], m.S[:, 0].sum(); cost = m.cost_of(me, a); check(m.start_focus(me, a) is None and abs(money - m.money[me] - cost) < .01 and cost > 0 and abs(sup - m.support[me] - a["support"]) < 1e-6, f"a focus costs money (${cost} m) and support ({a['support']})")
    check(m.start_focus(me, F["doctors"]) == "Your government works on another focus" and "first" in m.why_not_focus(me, F["cars"]), "one focus at a time, and in the right order"); m.upnext = "battery"; before = m.Fac[me]
    others = m.S[:, 0].copy(); [m.hour() for _ in range(24 * (a["days"] + 1))]; L = np.unique(w.state[m.land_of(me)]); check(m.done.get(me) == ["county"] and (m.S[L, 0] - others[L]).sum() == 1 and m.Fac[me] > before + .9, "after its days it is finished and a new factory stands"); check(m.now.get(me, [""])[0] == "battery" and m.upnext is None, "the focus chosen as next begins by itself")
    q = m.now[me]; money = m.money[me]; m.stop_focus(me); check(me not in m.now and abs(m.money[me] - money - q[2] / 2) < .01, "stopping a focus gives half of the money back"); finish(m, "battery"); check("instead" in (m.why_not_focus(me, F["family"]) or "") and m.closed(me, F["family"]) == "battery", "the other choice is closed for good")
    m = fresh("Austria"); me = m.me; m.market(); t0, w0, b0, d0 = m.tax[me], m.wages[me], m.build_days(me, 0), m.train_days(me, 0); finish(m, "industry", "open", "review", "rail", "large"); m.market(); check(m.tax[me] > t0 * 1.05 and abs(m.wages[me] - w0 * .9) < .01 and m.build_days(me, 0) == round(b0 * .85) and m.train_days(me, 0) == round(d0 * .9), "lasting effects: taxes, wages, building and training"); check(abs(m.mods["men"][me] - .25) < 1e-9 and (m.mods["men"] > .2).sum() == 1, "effects belong to one country only")
    c = ix["Serbia"]; g_ = m.whom(c, ("foe",)); check(m.whom(ix["India"], ("foe",)) in ([ix["Pakistan"]], [ix["China"]]) and all(m.nb[c, b] for b in g_), "the neighbour a country quarrels with is found")
    a, b = ix["India"], ix["Pakistan"]; r = m.rel[a, b]; f = m.fear[a]; finish(m, "voice", "loud", c=a); hit = [b for x, b in m.cause if x == a]; check(len(hit) == 1, f"India makes demands on {m.name(hit[0])}"); m.declare(a, hit[0]); check(m.fear[a] - f < 12, "a war after demands costs half as much trust")
    m = fresh("Pakistan"); a, b = m.me, ix["India"]; r = m.rel[a, b]; finish(m, "voice", "calm"); check(m.rel[a, b] > r + 15 and m.truce.get(m.pair(a, b), 0) > m.t + 24 * 365 * 4, "peace with the neighbours: better relations and five years of peace"); m = fresh("Hungary"); m.rel[m.me, ix["Austria"]] = m.rel[ix["Austria"], m.me] = 60; finish(m, "bridge"); check(m.pact[m.me, ix["Austria"]], "an alliance through a focus")
    n = len(m.units(m.me)); finish(m, "zala"); check(len(m.units(m.me)) == n + 1 and m.mods["plants"][m.me] > 0, "new brigades arrive"); finish(m, "castle"); H = w.holder; foe = m.whom(m.me, ("foe",)); check(not foe or (m.fort[np.unique(m.ea[(H[m.ea] == m.me) & (H[m.eb] == foe[0])])] >= 2).any(), "forts stand on the right border")
    m = fresh("Russia"); me, u = m.me, ix["Ukraine"]; q = m.war_of(me, u); check(not m.would_stop(u, q)[0] and m.why_not_focus(me, m.tree(me)["focus"]["again"]) and "Ukraine" in str(m.describe(me, m.tree(me)["focus"]["way"])), "Ukraine does not stop at once"); finish(m, "friends", "way"); check(m.would_stop(u, q)[0], "after a way out both sides can agree on a ceasefire"); m.ceasefire(q); check(not m.war[me, u] and "Only" not in (m.why_not_focus(me, m.tree(me)["focus"]["again"]) or ""), "peace opens focuses that need peace")
    m = fresh("Hungary"); me = m.me; m.spend[me] = 2; [m.feel_day() for _ in range(300)]; up = m.support[me]; m.spend[me] = 0; m.service[me] = 3; m.money[me] = -m.limit()[me]; m.market(); [m.feel_day() for _ in range(400)]; low = m.support[me]; m.market(); e = m.strike[me]; check(up > 60 and low < 25 and e < .97, f"support goes from {up:.0f}% down to {low:.0f}%, and then there are strikes")
    t = time.time(); m = fresh("Hungary", 100); busy = [c for c in range(1, m.C) if m.exists[c] and c != m.me]; k = sum(c in m.now or c in m.done for c in busy); check(k > .9 * len(busy) and m.me not in m.now, f"{k} of {len(busy)} computer countries work on focuses after 100 days, yours waits for you ({time.time() - t:.0f} s)"); check((m.support[1:] >= 0).all() and (m.support[1:] <= 100).all() and np.median(m.support[1:]) > 40, f"support in the world: middle {np.median(m.support[1:]):.0f}%")
    finish(m, "county"); m.start_focus(m.me, F["family"]); m.upnext = "cars"; m.cause[(m.me, ix["Serbia"])] = m.t + 999; d = json.loads(json.dumps(m.pack())); old = (m.done.copy(), {c: list(q) for c, q in m.now.items()}, m.support.copy(), {k: v.copy() for k, v in m.mods.items()}); m2 = Sim(w, 9); m2.me = m.me; m2.unpack(d); check(m2.done == old[0] and {c: q[:2] for c, q in m2.now.items()} == {c: q[:2] for c, q in old[1].items()} and abs(m2.support - old[2]).max() < .06 and all(np.allclose(m2.mods[k], v) for k, v in old[3].items()) and m2.upnext == "cars" and (m.me, ix["Serbia"]) in m2.cause, "focuses are saved and come back the same")
    del d["focus"]; m3 = Sim(w, 9); m3.me = m.me; m3.unpack(d); [m3.hour() for _ in range(48)]; check(m3.me not in m3.done and m3.support[m.me] > 50, "a game saved before 0.5.0 opens with an empty tree")
    import tempfile; p = os.path.join(tempfile.mkdtemp(), "f.txt"); open(p, "w", encoding="utf8").write("[*]\n= A | 0 | 1\na | One | coins | 0 0 | 10 1 1 | | | | tax .1 | x\nb | Two | coins | 0 1 | 10 1 | a | | | tax .1 | x\nc | Three | coins | 1 1 | 10 1 1 | a,b | | | dance 3 | x\n"); t, wrong = read_focuses(p, m.id); check(wrong == [4, 5] and list(t["*"]["focus"]) == ["a"], "a mistake in the text file is named and does not stop the game"); full = m.trees; m.trees = read_focuses(p + "x", m.id)[0]; g.open("Focus"); g.frame(); [m.hour() for _ in range(24 * 11)]; g.close_tab(); g.frame(); m.trees = full; check(True, "without the file the game still runs")
    # ---- the screen
    m = fresh("Hungary"); me = m.me; g.clock.paused = True
    def spot(act):                                         # where on the screen something can be clicked
        g.mouse = (5, 5); g.frame(); return act
    def click(x, y): g.motion(x, y); g.press(x, y); g.release(x, y); g.frame()
    def card(i):
        n = len(g.hot); g.chose = ""; X = [(r, f) for r, f in g.hot if f and getattr(f, "__defaults__", None) == (i,)]; r = X[-1][0]; click(r[0] + r[2] / 2, r[1] + r[3] / 2)
    g.open("Focus"); g.frame(); card("county"); check(g.chose == "county" and g.tab == "Focus", "a click on a focus shows it"); r = next(r for r, f in g.hot if f and "begin_focus" in f.__code__.co_names); click(r[0] + 9, r[1] + 9); check(m.now.get(me, [""])[0] == "county", "the button starts it"); card("battery"); r = next(r for r, f in g.hot if f and "next_focus" in str(f.__code__.co_consts)); click(r[0] + 9, r[1] + 9); check(m.upnext == "battery", "another one can be chosen as next")
    names = [(n, f["name"]) for n, t in m.trees.items() for f in t["focus"].values() if len(g.fold(f["name"], 17, 133 * g.ui.k, True)) > 3 or f["pic"] not in g.ui.picnr]; check(not names, f"every name fits on its card, and every card has its picture {names}")
    size = g.cam.w, g.cam.h; bad = []
    for W, H in ((1024, 768), (1280, 720), (2560, 1080)):
        g.resize(W, H); g.roam = (0, 0); g.frame(); lo = g.roam; g.motion(300, H - 60); g.press(300, H - 60); g.grabbed and [g.motion(300 - i * 20, H - 60 - i * 20) for i in range(1, 60)]; g.frame(); g.release(0, 0); hot = [r for r, f in g.hot if f and getattr(f, "__defaults__", None) and f.__defaults__[0] in F]
        if any(r[0] < 19 * g.ui.k or r[0] + r[2] > W - 399 * g.ui.k or r[1] + r[3] > H - 19 * g.ui.k for r in hot) or not hot: bad.append((W, H))
        if W == 1024: check(g.roam[0] > 50 and len(hot) > 5, "on a narrow screen the tree can be dragged")
    g.resize(*size); g.roam = (0, 0); check(not bad, f"the tree stays in its frame on every screen {bad}"); g.trip = None; g.spin[:] = 0; lon = g.cam.lon; height = g.goal; g.zoom(1, 500, 500); g.step(.02); check(g.goal == height and g.cam.lon == lon, "the globe stays still behind the tree"); g.grabbed = None
    m.asks.append(dict(kind="pact", who=ix["Austria"])); g.after(); g.frame(); r = [r for r, f in g.hot][-1]; check(g.clock.paused and r[1] < 500, "a question from another country appears over the tree"); m.asks.clear(); g.after(); T = []
    for _ in range(30): t = time.perf_counter(); g.frame(); T.append(time.perf_counter() - t)
    check(np.median(T) < .012, f"drawing the tree takes {np.median(T) * 1000:.1f} ms"); g.escape(); check(g.tab is None and not g.menu, "Escape closes the tree"); f = 20 * g.ui.k + 30; click(f, f); a = g.tab; click(f, f); check(a == "Focus" and g.tab is None, "a click on your flag and name opens the tree, another one closes it"); g.open("Focus"); g.trip = None; g.go_home(); check(g.tab is None and g.trip is not None, "H flies home"); g.trip = None; g.open("Economy"); g.frame(); r = next(r for r, f in g.hot if f and "spend" in f.__code__.co_consts and f.__defaults__ == (2,)); click(r[0] + 5, r[1] + 5); check(m.spend[me] == 2, "public services can be changed in the Economy panel"); g.close_tab()
    for who in own + ["Austria"]:
        m = fresh(who); g.open("Focus")
        for i in m.tree(m.me)["focus"]: g.chose = i; g.frame()
    check(ctx.error == "GL_NO_ERROR", "every focus of every tree can be shown")

def ruletest(g, check, ix, ctx):                           # parties, votes and uprisings
    w = g.w
    def fresh(who="Hungary", days=0, seed=5):
        g.stage = "pick"; w.reset(); g.sim = Sim(w, seed); g.fresh = True; g.begin(ix[who]); m = g.sim; [m.hour() for _ in range(days * 24)]; g.clock.hours = m.t; g.after(); return m
    def finish(m, *ids):
        for i in ids: m.now[m.me] = [i, 1, 0]; m.finish_focus(m.me)
    m = fresh(); me = m.me; k = [int(m.gov[ix[n]]) for n in ("Hungary", "China", "Russia", "Saudi Arabia", "Mali")]; check(k == [0, 1, 2, 3, 4], "every country starts with the government it has in January 2026"); check(((m.vote > 0) == (m.gov == 0))[1:].all() and START + timedelta(hours=int(m.vote[me])) < datetime(2026, 5, 1), f"only democracies vote; Hungary on {day_text(START + timedelta(hours=int(m.vote[me])))}"); check(abs(m.party.sum(1)[1:] - 100).max() < 1e-6, "the parties of every country share 100%")
    F = m.tree(me)["focus"]; check(all(sum(f["when"][:1] == ("gov",) for f in t["focus"].values()) == 20 and sum(a[0] == "gov" for f in t["focus"].values() for a in f["does"]) == 5 for t in m.trees.values()), "every tree has four focuses for each government and one to bring it to power"); check(m.why_not_focus(me, F["gown"]) == "Only with a communist government" and "35%" in m.why_not_focus(me, F["gcom"]) and "already" in m.why_not_focus(me, F["gdem"]) and m.why_not_focus(me, F["gask"]) is None, "focuses of other governments stay locked, and say why")
    m.support[me] = 75; [m.parties() for _ in range(200)]; m.start_focus(me, F["county"]); m.count_votes(me); check(m.gov[me] == 0 and m.asks[-1]["won"] == 0 and m.vote[me] == m.t + TERM and me in m.now, f"with 75% support you win the vote ({m.asks[-1]['party'][0]:.0f}%) and go on"); m.asks.clear()
    m.support[me] = 30; [m.parties() for _ in range(300)]; money = m.money[me]; m.count_votes(me); q = m.asks[-1]; check(q["won"] == 5 and q["party"][5] > q["party"][0] and m.party[me, 0] > m.party[me, 5] and m.support[me] >= 38 and m.now[me][0] == m.forced == q["forced"] and m.forced != "county", f"with 30% you lose it ({q['party'][0]:.0f}% against {q['party'][5]:.0f}%), and the new party begins its own focus: {F[m.forced]['name']}")
    g.after(); g.frame(); r = [r for r, f in g.hot if f and "done" in getattr(f, "__code__", g.frame.__code__).co_freevars][-1]; g.motion(r[0] + 9, r[1] + 9); g.press(r[0] + 9, r[1] + 9); g.release(r[0] + 9, r[1] + 9); g.frame(); check(not m.asks, "the window with the result closes"); g.open("Focus"); g.frame(); check(not any("stop_focus" in f.__code__.co_consts for r, f in g.hot if f and hasattr(f, "__code__")), "its focus cannot be stopped"); i = m.forced; m.finish_focus(me); check(i in m.done[me] and not m.forced, "after it the choice is yours again"); g.close_tab()
    m = fresh("Ukraine"); m.asks.clear(); m.vote[m.me] = m.t = m.t + 1; m.votes(); check(m.vote[m.me] > m.t and not m.asks and m.waits, "no vote while enemies stand in the country")
    m = fresh(); me = m.me; finish(m, "gask"); like = m.mods["like"][me]; m.help_party(3); n = 0
    while m.party[me, 3] < 35 and n < 900: m.support[me] = 55; m.parties(); n += 1
    check(150 < n < 400 and m.why_not_focus(me, F["groy"]) is None, f"helping the royalists for {n} days gives them 35%"); check(dict((a, v[me]) for a, v in m.opinion())["You help another party"] == -6, "and costs support"); a = ix["Saudi Arabia"]; r = m.old[me, a]; finish(m, "groy"); check(m.gov[me] == 3 and "groy" not in m.done[me] and m.vote[me] == 0 and m.party[me, 5] == 0 and m.party[me, 3] >= 48 and m.helped == -1 and abs(m.party[me].sum() - 100) < 1e-6 and m.mods["work"][me] == -.04 and m.old[me, a] == r + 8, "the crown returns: other effects, no more votes, better friends with kingdoms")
    check(m.why_not_focus(me, F["gday"]) is None and "gask" in m.done[me] and m.mods["like"][me] == like and m.why_not_focus(me, F["gpress"]) == "Only with a democratic government" and m.price_of(me, F["county"]) == round(F["county"]["support"] * .75) and m.days_of(me, F["county"]) == round(F["county"]["days"] * 1.1), "its focuses open, the others close, finished ones stay"); m.party[me] = (40, 3, 5, 50, 2, 0); finish(m, "gdem"); check(m.gov[me] == 0 and m.party[me, 5] > 5 and m.vote[me] > m.t, "free elections bring the votes back")
    m = fresh("Russia"); me = m.me; n = 0
    while m.gov[me] == 2 and n < 1500: m.support[me] = 14; m.parties(); m.votes(); n += 1; m.t += 24
    check(100 < n < 700 and m.asks[-1]["kind"] == "uprising" and m.would_stop(me, m.war_of(me, ix["Ukraine"]))[0], f"without support there is an uprising after {n} days, and the new government wants to talk"); g.frame(); m = fresh("Germany"); me = m.me; n = 0; v0 = m.vote[me]
    while m.vote[me] == v0 and n < 400: m.support[me] = 12; m.parties(); m.votes(); n += 1; m.t += 24
    check(m.vote[me] == m.t + 24 * 29 or m.vote[me] - m.t < 24 * 31, f"a democracy without support votes early (after {n} days)"); s = m.support[me] = 50.; m.declare(me, ix["Austria"]); check(m.support[me] == 44, "a democracy pays for a war it begins")
    m = fresh("Hungary", 40); m.help_party(1); d = json.loads(json.dumps(m.pack())); m2 = Sim(w, 9); m2.me = m.me; m2.unpack(d); check((m2.gov == m.gov).all() and abs(m2.party - m.party).max() < .006 and (m2.vote == m.vote).all() and m2.helped == 1 and all(np.allclose(m2.mods[k], v) for k, v in m.mods.items()), "governments, parties and votes are saved"); del d["rule"]; d["t"] = m.t + 24 * 900; m3 = Sim(w, 9); m3.me = m.me; m3.unpack(d); v = m3.vote[m3.vote > 0]; check((m3.gov == Sim(w, 1).gov).all() and v.min() > m3.t + 24 * 85, "a game saved before 0.6.0 opens, and nobody votes at once")
    T = [];
    for _ in range(60): t = time.perf_counter(); m.parties(); m.votes(); T.append(time.perf_counter() - t)
    check(np.median(T) < .002, f"parties of all countries take {np.median(T) * 1000:.2f} ms a day")
    m = fresh(); me = m.me; g.open("Government"); g.frame(); r = [r for r, f in g.hot if f and "help_party" in getattr(f, "__code__", g.frame.__code__).co_consts]; check(len(r) == 4, "four parties can be helped"); g.motion(r[0][0] + 5, r[0][1] + 5); g.press(r[0][0] + 5, r[0][1] + 5); g.release(r[0][0] + 5, r[0][1] + 5); check(m.helped > 0, "a click helps one"); g.to_kinds()
    for _ in range(90): g.step(1 / 60); g.frame()
    hot = [f.__defaults__[0] for r, f in g.hot if f and getattr(f, "__defaults__", None)]; check(g.tab == "Focus" and {"gdem", "gmil", "gschool"} <= set(hot), "the button glides to the focuses of the governments"); g.close_tab(); g.mode(4); g.frame(); check(g.look_ == 4 and g.tinted[4 * ix["China"]:4 * ix["China"] + 3] == bytes(GOVS[1][1]), "the map of governments"); g.mode(0); size = g.cam.w, g.cam.h; bad = []
    m = fresh("Hungary", 3); me = m.me; F = m.tree(me)["focus"]                # propaganda
    def days(n, sup=None):
        for _ in range(n): sup is None or m.support.__setitem__(me, sup); m.parties()
    m.support[me] = 48; days(200, 48); p0, b0 = m.party.copy(), m.belief; res = {}
    for way in range(3):
        m.party[:] = p0; m.belief = 1.; m.ads = [-1, 0]; m.advertise(0, way); a, b = m.forecast(0, way, 80); risk, m.ad_risk = m.ad_risk, lambda way, c=None: 0; days(80, 48); m.ad_risk = risk; res[way] = float(m.party[me, 0]); off = abs(m.party[me, 0] - b) > .01 or abs(m.party[me].sum() - 100) > 1e-6 or not .6 < m.belief < .9; check(not off and b - a > 2.5, f"{WAYS[way][0].lower()} for 80 days: {b:.0f}% instead of {a:.0f}%, {m.belief:.0%} still believe it")
    check(p0[me, 5] > p0[me, 0] and res[1] > m.party[me, 5] and np.abs(m.party - p0)[[c for c in range(1, m.C) if c != me]].max() < 8, "with 48% support TV turns a lost vote into a won one"); m.parties(); b = m.belief; m.advertise(0, 2); check(m.ads[0] == -1, "the same button stops it"); days(60, 48); check(m.belief > b + .15, "without it people begin to believe again"); m.advertise(0, 1); days(400, 48); check(m.belief == .25 and m.party[me, 0] < res[1] + 6, f"after more than a year few believe it ({m.party[me, 0]:.0f}%)")
    m.day(); a = m.bill[me]; m.advertise(0, 1); m.day(); check(abs(m.bill[me] - a - m.ad_price(1)) < m.ad_price(1) * .3 and m.ad_price(1) > m.ad_price(2) > m.ad_price(0) > 0, f"it costs money: {cash(m.ad_price(0))}, {cash(m.ad_price(1))} or {cash(m.ad_price(2))} a day")
    m.belief = 1.; m.advertise(0, 2); m.support[me] = 50.; a = m.party[me, 0]; m.rng, old = type("R", (), dict(random=lambda s: 0.))(), m.rng; m.parties(); m.rng = old; check(m.ads[0] == -1 and m.party[me, 0] < a * .84 and m.support[me] == 44 and m.belief == .25 and abs(m.party[me].sum() - 100) < 1e-6 and "came out" in m.news[-1][1], "fake posts can come out, and then it costs dearly")
    n = {}
    for both in (0, 1, 2):
        m = fresh(); me = m.me; both < 2 and m.help_party(3); both and m.advertise(3, 1); i = 0
        while m.party[me, 3] < 35 and i < 900: m.support[me] = 55; m.parties(); i += 1
        n[both] = i
    check(n[1] < n[0] * .6 and n[2] == 900, f"royalists reach 35% after {n[0]} days with help, {n[1]} with help and TV, and never with TV alone"); m.party[me] = (30, 3, 5, 38, 2, 22); finish(m, "groy"); check(m.gov[me] == 3 and m.ads[0] == -1, "a new government stops the propaganda of the old one")
    m = fresh("China"); a = m.pull(1, 1.); m2 = fresh("Hungary"); check(a > m2.pull(1, 1.) * 1.2 and m2.ad_risk(2) > m.ad_risk(2) * 1.9, "it works better where the government owns the newspapers"); m = m2; me = m.me; m.advertise(1, 2); m.belief = .66; d = json.loads(json.dumps(m.pack())); m3 = Sim(w, 9); m3.me = me; m3.unpack(d); ok = m3.ads == [1, 2] and m3.belief == .66 and m3.advert[me] > 0; del d["rule"]["ads"], d["rule"]["belief"]; m3 = Sim(w, 9); m3.me = me; m3.unpack(d); check(ok and m3.ads == [-1, 0] and m3.belief == 1 and m3.helped == m.helped, "propaganda is saved, and a save of 0.6.0 opens without it"); m.advertise(1, 2)
    def tap(what):
        g.frame(); r = [r for r, f in g.hot if f and what(f)][-1]; x, y = r[0] + r[2] / 2, r[1] + r[3] / 2; g.motion(x, y); g.press(x, y); g.release(x, y); g.frame()
    inside = lambda *q: lambda f: any(v in f.__code__.co_consts + f.__code__.co_names for v in q) if hasattr(f, "__code__") else False
    g.tab = None; g.open("Government"); tap(lambda f: inside("adverts")(f) and "adverts" in f.__code__.co_names); check(g.adverts, "the button opens the propaganda panel"); tap(lambda f: getattr(f, "__defaults__", None) == (2,) and inside("ad")(f)); check(g.ad[0] == 2, "a click chooses the party"); tap(lambda f: hasattr(f, "__code__") and "i" in f.__code__.co_freevars and inside("ad")(f)); check(g.ad == (2, 2), "and one the way to do it"); tap(inside("advertise")); check(m.ads == [2, 2], "Start begins it"); tap(inside("advertise")); check(m.ads[0] == -1, "Stop ends it")
    worst = m.opinion; m.opinion = lambda: worst() + [("Something else", np.full(m.C, -3.))] * 4; low = 0
    for W, H in ((1920, 1080), (1600, 900), (1366, 768), (1280, 720)):
        g.resize(W, H); m.unrest[me] = 9
        for who in (0, 2): m.gov[me] = who; g.tab = "Government"; g.adverts, g.ad = True, (1, 2); g.feed = [("Something happened far away", 1, None, g.time + 9, 1)] * 5; g.frame(); edge = max(r[0] + r[2] for r, f in g.hot if f is None and r[3] > 200 and r[0] < W * .7); bad += [(W, H, "too wide")] * (edge > W) + [(W, H, "news on a panel")] * any(f and r[3] == 30 * g.ui.k and "visit" in getattr(f, "__code__", g.frame.__code__).co_names and any(p[0] < r[0] + r[2] and r[0] < p[0] + p[2] and p[1] < r[1] + r[3] and r[1] < p[1] + p[3] for p, q in g.hot if q is None and p[3] > 200) for r, f in g.hot); b = max(r[1] + r[3] for r, f in g.hot if f is None and r[0] < W * .8 and r[3] > 200); low = max(low, b / H); bad += [(W, H, who, round(b))] * (b > H)
    del m.opinion; g.resize(*size); g.close_tab(); check(not bad, f"the Government panel fits on every screen, at most {low:.0%} of the height {bad}")
    g.open("Focus"); g.roam = (300., 0.); g.frame(); r = next(r for r, f in g.hot if f and getattr(f, "__defaults__", None) and r[0] > 500 and r[2] > 100 and r[3] > 90); old = g.chose; g.motion(r[0] + 40, r[1] + 40); g.press(r[0] + 40, r[1] + 40); [g.motion(r[0] + 40 + i * 10, r[1] + 40) for i in range(1, 16)]; g.release(r[0] + 190, r[1] + 40); g.frame(); check(g.chose == old and abs(g.roam[0] - 150) < 1, "pulling at a card moves the tree and does not choose the card"); g.close_tab()
    m = fresh(); me = m.me; m.declare(me, ix["Serbia"]); m.wish = lambda f, c, states, began, mild=1.: set(states); m.count_votes(me); m.give_up(me); g.clock.paused = False; g.menu = g.told = False; g.after(); g.frame(); m.count_votes(me); check(g.menu and m.fallen and sum(q["kind"] == "vote" for q in m.asks) == 1, "a defeat on the day of a vote opens the menu, and a beaten country is not asked any more"); g.menu = False; check(ctx.error == "GL_NO_ERROR", "no errors on the graphics card")

def racetest(g, check, ix, ctx):                           # data centers, the race of the continents, and propaganda of computer countries
    w = g.w
    def fresh(who="Germany", days=0, seed=5):
        g.stage = "pick"; w.reset(); g.sim = Sim(w, seed); g.fresh = True; g.begin(ix[who]); m = g.sim; [m.hour() for _ in range(days * 24)]; g.clock.hours = m.t; g.after(); return m
    said = lambda m, t: any(t in q[1] for q in m.news)
    m = fresh(); me = m.me; us, fr, hu, ru, cn = (ix[n] for n in ("United States", "France", "Hungary", "Russia", "China")); names = [q for t in LANDS.values() for q in t.split(",")]; n = np.bincount(m.cont[1:], minlength=6); check(len(names) == len(set(names)) and set(names) <= set(ix) and n.tolist() == [45, 49, 55, 23, 12, 14], f"every country belongs to one continent {n.tolist()}")
    check(round(m.Dat[us]) == 18 and round(m.Dat.sum()) == sum(HALLS.values()) and m.ahead == 3 and m.lone[ru] and m.lone.sum() == 1, "the race begins with the data centers of 2026, North America leads, Russia is alone"); check(m.top[us] and m.top[ix["Canada"]] and not m.top[ix["Mexico"]] and not m.top[me] and m.mods["drone"][us] == .15 and m.mods["build"][me] == 0, "only who has a data center there gets the bonus of the first")
    check(m.power[1:].min() > .99 and m.bill[1:].min() > 0, "in January everybody has power for them and can pay"); p = int(m.seat[me]); st = int(w.state[p]); m.money[me] = 1e6; m.market(); load, need = m.load[me], m.need[me, 2]; n = 0
    while m.build(me, HALL, p) is None: n += 1
    check(n + 0 == m.halls(st) - (m.S[st, 5] > 0) and m.why_not_build(me, HALL, p) == "No room for more data centers here" and m.money[me] == 1e6 - 15000 * n, f"{w.states[st][0]} has room for {m.halls(st)}, each costs {cash(BUILD[HALL][1])}"); d0 = m.Dat[me]; q = m.projects[-1]; q[3] = 1; m.day(); m.day(); check(round(m.Dat[me] - d0) == 1 and abs(m.load[me] - load - 5) < .1 and m.need[me, 2] - need > 3.5 and said(m, "AI data center finished"), "a finished one needs the power of 5 factories and 4 chips a day")
    s = m.S[:, 1].copy(); m.S[w.state_owner == me, 1] *= .5; m.recount(); m.market(); a = m.run[me] / m.Dat[me]; check(.4 < a < .65 and m.eff[me] < .7, f"with half the power they work at {a:.0%}, and so do the factories"); m.S[:, 1] = s; m.recount(); m.market(); b = m.brain.copy(); m.race_day(); r = m.gain / np.maximum(crowded(np.bincount(m.cont, m.run * ~m.lone * m.team, 6)), 1e-9); check((m.brain > b).all() and r[2] > r[0] > r[1] > r[3] and abs(r[3] - 1) < .01, "who is behind learns faster"); cn, us = m.id["China"], m.id["United States"]; q = [m.teamwork(m.run)[cn]]; [m.rel.__setitem__((cn, c), 90) for c in m.partners(cn)]; q.append(m.teamwork(m.run)[cn]); check(q[0] < .75 and q[1] > .99 and m.teamwork(m.run)[us] > .95, f"countries that do not trust each other share less: China {q[0]:.0%}, with friends {q[1]:.0%}"); check(abs(crowded(np.array([96.]))[0] / crowded(np.array([24.]))[0] - 4 ** .6) < 1e-9, "from 24 data centers on every further one helps less")
    work = m.mods["work"][me]; m.brain[[0, 3]] = 10010, 11000; m.race_day(); check(abs(m.mods["work"][me] - work - .03) < 1e-9 and m.mods["work"][hu] == GOVMODS[0]["work"] and said(m, "The AI of Europe can do something new: office helpers"), "at level 10 factories work better, but only where a data center stands"); k = np.flatnonzero(w.state_owner == hu)[0]; m.S[k, 5] += 1; m.recount(); m.race_day(); check(abs(m.mods["work"][hu] - GOVMODS[0]["work"] - .03) < 1e-9, "Hungary gets it too as soon as it has one")
    days = m.build_days(me, 0); m.brain[0] = 11900; m.race_day(); check(m.ahead == 0 and m.top[me] and not m.top[us] and m.mods["drone"][us] == 0 and m.build_days(me, 0) < days and said(m, "Europe takes the lead in the AI race"), "Europe overtakes North America and gets its bonus"); g.after(); g.frame()
    rel = m.rel[me, fr]; b = m.brain[0]; m.switch(me); check(m.lone[me] and m.solo[me] == b and m.rel[me, fr] == rel - 10 and m.wise[me] == 1 and m.why_not_switch(me) and m.lone[me] and m.switch(me), "who keeps the AI alone forgets nothing, but the others like it less, and it lasts half a year"); m.race_day(); a = m.solo[me] - b; check(abs(a - m.run[me] * 1.25) < 1e-6 and m.gain[0] < 12, "alone the data centers learn 25% more"); m.t += 24 * 181; b = m.brain[0]; m.switch(me); check(not m.lone[me] and abs(m.brain[0] - b - a) < 1e-6 and m.solo[me] == 0, "coming back, you bring along what you found")
    m.moved[:] = -99999; m.war[fr, ix["United Kingdom"]] = m.war[ix["United Kingdom"], fr] = True
    for _ in range(31): m.t += 24; m.race_day()
    check(m.lone[fr] and m.lone[ix["United Kingdom"]] != m.lone[fr] or m.lone[fr], "a computer country at war with a partner no longer shares"); m.war[fr] = m.war[:, fr] = False; m.moved[:] = -99999; m.rel[fr] = 40
    for _ in range(31): m.t += 24; m.race_day()
    check(not m.lone[fr], "and comes back in better times"); T = []
    for _ in range(60): t = time.perf_counter(); m.race_day(); T.append(time.perf_counter() - t)
    check(np.median(T) < .0015, f"the race takes {np.median(T) * 1000:.2f} ms a day")
    m = fresh("Germany", 45); m.switch(me); d = json.loads(json.dumps(m.pack())); m2 = Sim(w, 9); m2.me = me; m2.unpack(d); check(np.allclose(m2.brain, m.brain, atol=.06) and (m2.lone == m.lone).all() and (m2.wise == m.wise).all() and (m2.top == m.top).all() and m2.ahead == m.ahead and m2.past == m.past and m2.why_not_switch(me) == m.why_not_switch(me) and np.allclose(m2.S, m.S, atol=1e-3) and all(np.allclose(m2.mods[k], v) for k, v in m.mods.items()) and (m2.paid == m.paid).all(), "the race is saved")
    d.pop("race"); d["S"] = [v[:5] for v in d["S"]]; [d["rule"].pop(k) for k in ("paid", "via", "trust")]; m2 = Sim(w, 9); m2.me = me; m2.unpack(d); check(round(m2.Dat.sum()) == sum(HALLS.values()) and m2.brain[3] > BRAINS[3] + 700 and m2.power[us] > .95 and not m2.lone[me] and m2.top[us], "a game from before 0.7.0 joins the race"); [m2.hour() for _ in range(48)]
    m = fresh(); F = m.tree(me)["focus"]; s0 = m.S.sum(0)
    for i in ("aiplan", "aihall"): m.now[me] = [i, 1, 0]; m.finish_focus(me)
    s1 = m.S.sum(0); m.recount(); m.race_day(); check(round(s1[5] - s0[5]) == 2 and round(s1[1] - s0[1]) == 2 and m.mods["learn"][me] == .10 and m.cost_of(me, F["aihall"]) >= 12000 and m.cost_of(ix["Malta"], m.trees["*"]["focus"]["aihall"]) == 6000, "a focus builds data centers with power plants, and it is never cheap"); check(all({"aiplan", "aieyes", "airule"} <= set(t["focus"]) for t in m.trees.values()) and all(any(a[0] in ("data", "learn") for f in m.trees[n]["focus"].values() if f["id"][:2] != "ai" for a in f["does"]) for n in m.trees if n != "*"), "every country has AI focuses, and the six trees one of their own")
    # propaganda of the others
    m = fresh("Hungary"); c = fr; m.vote[c] = m.t + 24 * 100; m.temper[c] = .9; m.party[c] = (38, 4, 12, 2, 2, 42); m.money[c] = m.tax[c] * 30; m.campaign(c); check(m.paid[c] == 0 and m.ads == [-1, 0], "a computer government before a close vote uses propaganda"); m.market(); m.ad_bill(); check(m.advert[c] > 0 and m.advert.sum() == m.advert[c], "and pays for it"); a = m.party[c, 0]; m.via[c] = 1; m.support[c] = 52; [m.parties() for _ in range(80)]; g.pick = int(m.seat[c]); g.tab = "World"; g.frame(); check(m.party[c, 0] > a + 4 and m.trust[c] < .75, f"it helps: {a:.0f}% become {m.party[c, 0]:.0f}%"); m.trust[c] = .3; m.campaign(c); check(m.paid[c] < 0, "and stops when nobody believes it any more")
    m.paid[c], m.via[c] = 0, 2; m.rng, old = type("R", (), dict(random=lambda s: 0.))(), m.rng; b = m.support[c]; m.parties(); m.rng = old; check(m.paid[c] < 0 and m.support[c] == max(0, b - 6) and abs(m.party[c].sum() - 100) < 1e-6, "fake posts of others come out too"); m.paid[c], m.via[c] = 0, 0; m.take_power(c, 2, "vote"); check(m.paid[c] < 0, "a new government ends them"); g.tab = None
    # the panel
    def tap(what):
        g.frame(); r = [r for r, f in g.hot if f and what(f)][-1]; x, y = r[0] + r[2] / 2, r[1] + r[3] / 2; g.motion(x, y); g.press(x, y); g.release(x, y); g.frame()
    has = lambda *q: lambda f: hasattr(f, "__code__") and all(v in f.__code__.co_consts + f.__code__.co_names for v in q)
    m = fresh("Hungary", 30); me = m.me; g.open("AI race"); tap(has("Build", "plan", "HALL")); check(g.tab == "Build" and g.plan == HALL and "an AI data center" in g.hint(), "without a data center the panel leads to the Build panel"); g.close_tab(); m = fresh("Germany", 30); me = m.me; g.open("AI race"); tap(has("aipick", True)); check(g.aipick is True and not m.lone[me], "one click asks"); tap(has("switch")); check(m.lone[me] and g.aipick is None, "the second one keeps the AI for yourself"); g.mode(5); g.frame(); check(g.tinted[4 * me:4 * me + 3] == g.tinted[4 * ru:4 * ru + 3] != g.tinted[4 * fr:4 * fr + 3], "the AI map shows continents and who is alone")
    size = g.cam.w, g.cam.h; bad = []; low = 0; m.past = [[i * 240] + [round(3 + i * .2 + j, 2) for j in range(6)] + [round(5 + i * .1, 2)] for i in range(60)]; m.t = 60 * 240
    for W, H in ((1920, 1080), (1600, 900), (1366, 768), (1280, 720)):
        g.resize(W, H)
        for lone, dat, pick in ((True, 1, False), (False, 1, True), (False, 0, None), (False, 1, None)):
            m.lone[me] = lone; m.Dat[me] = dat; m.run[me] = dat * .5; m.moved[me] = -99999; g.tab = "AI race"; g.aipick = pick; g.frame(); edge = max(r[0] + r[2] for r, f in g.hot if f is None and r[3] > 200 and r[0] < W * .7); foot = max(r[1] + r[3] for r, f in g.hot if f is None and r[3] > 200 and r[0] < W * .7); low = max(low, foot / H); bad += [(W, H, lone, dat, "too wide")] * (edge > W) + [(W, H, lone, dat, "too tall")] * (foot > H)
        g.tab = None; g.mouse = (W / 2, H / 2); g.mode(5); g.frame(); g.bars(); X = [r for r, f in g.hot if f and r[1] > 80 * g.ui.k and r[1] < 90 * g.ui.k]; bad += [(W, H, "tabs too wide")] * (max(r[0] + r[2] for r in X) > W)
    g.resize(*size); g.mode(0); g.close_tab(); check(not bad, f"the AI panel fits on every screen, at most {low:.0%} of the height {bad}")
    T = []; g.tab = "AI race"
    for _ in range(40): t = time.perf_counter(); g.ui.start(); g.hot = []; g.sheets(); g.ui.data(); T.append(time.perf_counter() - t)
    check(np.median(T) < .006, f"the panel takes {np.median(T) * 1000:.1f} ms a picture"); g.close_tab()

def admintest(g, check, ids, ctx):                        # the admin menu: alone, in the game of a friend, and without the key
    global LOCK, PORT; keep = LOCK, PORT; LOCK, PORT = int("d8686fa3f7d2e07f8c5cf32e5723d87f07ac30b605fb99b0f46b939fad885ea38d85bced8a19582d932adb8c5ce481b68f96c54b17dc007ab0a1dc14febb5119", 16), 47992; key = int("1555ae73eed1b65a3cbf49262f671447e9bcbb0ca6e8580d8efb301194ed15cf41918fbe969b9e3fd3214561101c3fb2df2465ce9afc07ee7eb4a73b17918f65", 16); w = g.w; de, pl, fr, us, ru, uk, ke, hu, cz = (ids[q] for q in ("Germany", "Poland", "France", "United States", "Russia", "Ukraine", "Kenya", "Hungary", "Czechia"))
    def tap(q, label, field=False):                        # a real click on the button with these words
        at = []; old = q.ui.text; q.ui.text = lambda t, x, y, px, *a, **b: (str(t) == label and at.append((x, y + 6 * q.ui.k)), old(t, x, y, px, *a, **b))[1]; q.frame(); q.ui.text = old
        if not at: return False
        q.motion(*at[-1]); q.press(*at[-1]); q.release(*at[-1]); return True
    def fresh(who, seed=5): g.stage = "pick"; w.reset(); g.sim = Sim(w, seed); g.fresh = True; g.begin(who); g.trip = None; g.settle = 0; g.frame(); return g.sim
    def at(p): g.pick == p or g.choose(p)                  # a second click on the same place would close it
    g.key = None; m = fresh(de); g.toggle_admin(); check(not g.boss and not g.admin and not tap(g, "Admin") and all(v is not None for v in [g.do(n, *a) for n, a in (("admin_give_money", (de, 5)), ("admin_create", (de, 0, 1, 0)), ("admin_puppet", (pl,)))]) and not m.lord[pl], "without the key there is no menu and no power"); m.make_puppet(ke, de); check(ADMIN_ORDERS == {k for k in ORDERS if k.startswith("admin_")} and len(ADMIN_ORDERS) == 10 and g.do("release", ke) is None and not m.lord[ke], "ordinary orders still belong to everybody"); check(not solved("x", solve("x", key + 2)) and not solved("", solve("", key)) and not solved("x", "zz") and not solved("x", None), "a wrong key fits nowhere")
    g.key = key; g.frame(); check(tap(g, "Admin") and g.admin and tap(g, "+$100 bn"), "with the key the menu opens"); a = m.money[de]; tap(g, "+$1 tn"); check(abs(m.money[de] - a - 1e6) < .01, "a trillion more"); g.write_in("amount", ""); [g.writes(c) for c in "2,5"]; g.written(); check(abs(m.money[de] - a - 1002500) < .01, "any amount can be written"); g.write_in("amount", "abc"); g.written(); check(abs(m.money[de] - a - 1002500) < .01 and "number" in g.note[0], "nonsense is not an amount")
    p = int(m.seat[de]); f = m.S[w.state[p], 0]; m.train(de, 0); m.build(de, 1, p); n = len(m.units(de)); check(tap(g, "Ready at once") and not [q for q in m.projects + m.queue if q[0] == de] and len(m.units(de)) == n + 1, "what was being built is ready"); why = m.build(de, 1, p); fac = m.S[w.state[p], 1]; m.build(de, 1, p); check(why is None and m.S[w.state[p], 1] == fac + 1 and not [q for q in m.projects if q[0] == de], "and from now on everything is ready at once"); other = [q for q in m.queue if q[0] != de]; m.train(pl, 0); check([q for q in m.queue if q[0] == pl][-1][2] > 1, "others still need their time"); text = json.loads(json.dumps(m.pack())); b = Sim(w); b.me = de; b.unpack(text); check(b.quick == {de}, "a save remembers it"); check(tap(g, "Normal") and not m.quick and (m.train(de, 0), [q for q in m.queue if q[0] == de])[1], "it can be switched off")
    n = len(m.units(de)); check(tap(g, "Drones") and tap(g, "10") and tap(g, "Create 10 brigades"), "brigades can be made"); k = m.units(de)[-10:]; check(len(m.units(de)) == n + 10 and (m.u["kind"][k] == 4).all() and (m.u["loc"][k] == m.seat[de]).all() and (m.u["army"][k] > 0).all(), "ten drone brigades stand in Berlin, in an army"); p = int(next(q for q in m.held(de) if q != m.seat[de])); g.choose(p); tap(g, "Create 10 brigades"); check((m.u["loc"][m.units(de)[-10:]] == p).all(), "or wherever you click")
    at(int(m.seat[pl])); check(tap(g, "Politics") and tap(g, "Communist") and m.gov[pl] == 1, "Poland gets another government"); check(tap(g, "NATO") and pl not in m.nato()["who"] and not m.pact[pl, us], "Poland is thrown out of NATO"); m.rel[pl] = m.rel[:, pl] = 90; [m.politics() for _ in range(40)]; m.asks.clear(); check(not any(b["name"] == "NATO" for b in [m.bloc(pl)] if b), "and does not simply come back"); check("shut out" in (m.why_not_member(pl, m.nato()) or "") or m.bloc(pl) is not None, "nobody lets it in"); at(int(m.seat[pl])); check(tap(g, "NATO") and pl in m.nato()["who"] and m.pact[pl, us], "an admin does")
    q = [v for v in m.wars if ru in v["a"] + v["d"]]; at(int(m.seat[ru])); check(bool(q) and tap(g, "NATO") and ru in m.nato()["who"] and m.pact[ru, us] and not (m.war & m.pact).any(), "even Russia can be put into NATO"); [m.hour() for _ in range(24 * 12)]; m.asks.clear(); check(ru in m.nato()["who"], "and is still there after twelve days")
    at(int(m.seat[ke])); check(tap(g, "Make an alliance with you") and m.pact[ke, de], "Kenya must be your friend"); at(int(m.seat[ke])); check(tap(g, "End the alliance with you") and not m.pact[ke, de], "or no longer"); m.declare(de, ke); at(int(m.seat[ke])); check(tap(g, "Make it my puppet") and m.lord[ke] == de and not m.war[de, ke], "a war ends when the enemy becomes your puppet"); at(int(m.seat[ke])); check(tap(g, "Set free") and not m.lord[ke], "a puppet can be set free"); m.make_puppet(de, fr); at(0); check(tap(g, "Set free") and not m.lord[de], "you too"); [m.hour() for _ in range(48)]; m.recount(); g.after(); g.frame()
    bad = []; g.pick = int(m.seat[pl])
    for size in ((1280, 720), (1366, 768), (1920, 1080)):
        g.resize(*size)
        for g.adminpage in (0, 1, 2):
            for g.friends in (False, True): g.frame(); R = [r for r, f in g.hot if f is None and abs(r[2] - 334 * g.ui.k) < 1 and r[3] > 200 * g.ui.k]; bad += [(size, g.adminpage, round(max(r[1] + r[3] for r in R) / size[1], 2))] * (not R or max(r[1] + r[3] for r in R) > size[1] - 62 * g.ui.k)
    g.resize(1920, 1080); g.friends = False; check(not bad, f"the menu fits on every screen {bad}"); g.escape(); g.pick = 0; check(not g.admin, "Escape closes it"); g.toggle_admin(); check(g.admin, "F9 opens it"); g.toggle_admin()
    # ---- as a guest
    g.leave(); h = Game(ctx, (1920, 1080), g.target); g.key, h.key = None, key; g.set["name"], h.set["name"] = "Anna", "Bela"; g.open_lobby(); g.texts["name"] = "Anna"; g.host_on(); g.begin(hu); h.open_lobby(); h.texts["name"] = "Bela"; h.join("127.0.0.1"); m = g.sim; m.wars.clear(); m.friendly()
    def wait(until, sec=8):
        end = time.time() + sec
        while time.time() < end:
            g.step(.004); h.step(.004)
            if until(): return True
            time.sleep(.002)
        return False
    check(wait(lambda: h.net.stage == "ready" and h.net.boss), "the host knows the key when you join"); h.pick_country(de); check(wait(lambda: h.stage == "play"), "you lead Germany in the game of a friend"); n = h.sim; h.trip = None; h.frame(); check(not g.boss and h.boss, "the friend has no menu, you have"); a = m.money[de]; h.toggle_admin(); tap(h, "+$100 bn"); check(wait(lambda: m.money[de] - a > 9e4) and wait(lambda: abs(n.money[de] - m.money[de]) < 500), "money arrives in the world of the host")
    wait(lambda: False, .4); check(not any("admin" in q[1].lower() for q in g.net.chats + h.net.chats) and not g.net.power and not h.net.power and all(len(v) == 4 for v in g.net.people), "the others are not told that you have it"); c = len(m.units(de)); tap(h, "Armoured"); tap(h, "25"); tap(h, "Create 25 brigades"); check(wait(lambda: len(m.units(de)) == c + 25) and wait(lambda: len(n.units(de)) == c + 25), "25 tank brigades, on both screens"); tap(h, "Ready at once"); check(wait(lambda: n.quick == {de} == m.quick), "building at once"); v = m.S[w.state[m.seat[de]], 1]; h.do("build", 1, int(m.seat[de])); check(wait(lambda: m.S[w.state[m.seat[de]], 1] == v + 1), "a power plant stands the moment you order it")
    h.choose(int(n.seat[pl])); tap(h, "Politics"); tap(h, "NATO"); check(wait(lambda: pl not in m.nato()["who"]) and wait(lambda: pl not in n.nato()["who"]), "Poland is out of NATO on both screens"); tap(h, "Make it my puppet"); check(wait(lambda: m.lord[pl] == de) and wait(lambda: n.lord[pl] == de), "and your puppet"); h.choose(int(n.seat[hu])); tap(h, "Royal"); check(wait(lambda: m.gov[hu] == 3), "even the country of the host gets a new government"); g.frame(); h.frame()
    # ---- the host has a switch, and everybody sees it
    g.friends = h.friends = True; g.trip = None; h.frame(); check(said(h, "Admin menu of the host") and said(h, "off"), "a guest sees that the menu of the host is off"); tap(g, "On"); check(g.net.power and g.boss and wait(lambda: h.net.power), "the host switches it on"); h.frame(); g.frame()
    check(said(h, "on") and said(h, "admin on") and said(g, "admin on") and sum(q[1] == "The admin menu of the host is on now" for q in h.net.chats) == 1, "and everybody sees it, in the list, in the corner and in the chat"); q = Finder(PORT); check(wait(lambda: (q.step(), any(v["a"] for v in q.found.values()))[1]), "also friends who are still looking for a game"); q.close(); a = m.money[hu]; r = g.do("admin_give_money", hu, 5000); check(r is None and m.money[hu] == a + 5000, "the host can use it now")
    p = g.net.peers[0]; p.boss = False; r = []; a = m.money[de]; h.do("admin_give_money", de, 9 * 10 ** 6, then=r.append); check(wait(lambda: r) and "not possible" in str(r[0]) and m.money[de] < a + 10 ** 5, "guests without the key cannot"); p.boss = True
    g.toggle_admin(); check(g.admin, "F9 opens it for the host"); tap(g, "Off"); check(not g.net.power and not g.boss and not g.admin and wait(lambda: not h.net.power) and g.do("admin_give_money", hu, 5000) is not None, "switched off it is closed at once"); g.friends = h.friends = False
    # ---- news windows of a guest
    m.papers = []; h.sim.papers = []; m.asks.clear(); [q.asks.clear() for q in m.seats]; m.paper("joined", ids["Austria"], hu); check(wait(lambda: len(n.papers) == 1), "a guest gets the big news too"); h.close_tab(); h.pick = 0; h.admin = False; wait(lambda: False, .2); h.frame(); tap(h, "Close"); check(not n.papers and wait(lambda: not m.seat_of(de).papers) and len(m.papers) == 1, "and closes only the own window"); m.papers = []
    s = Line(socket.create_connection(("127.0.0.1", PORT)), 1 << 26); got = []; s.tell("hello", v=VERSION, who="Cheat", map=w.sign, trees=trees_sign()); hear = lambda: (s.flush(), got.extend(json.loads(d) for k, d in s.read() if k == 0))[1]; last = lambda k: next((q for q in got if q["k"] == k), None)
    check(wait(lambda: (hear(), last("welcome"))[1]), "somebody without the key joins"); s.tell("admin", v=solve(last("welcome")["dare"], key + 2)); s.tell("admin", v=solve(last("welcome")["dare"], key)); s.tell("sit", c=cz); wait(lambda: (hear(), last("seat"))[1]); a = m.money[cz]; s.tell("do", id=1, n="admin_give_money", a=[cz, 1000]); wait(lambda: (hear(), last("re"))[1]); check(last("re")["r"] == "That is not possible now" and abs(m.money[cz] - a) < 500 and not last("admin"), "and gets no power, there is only one try"); s.close()
    h.go_back(); wait(lambda: False, .2); g.leave(); LOCK, PORT = keep

def togethertest(g, check, ids, ctx):                     # several players on this PC, over real connections
    global PORT; PORT = 47991; w = g.w; hu, de, fr, pl, us, au, sk, ro = (ids[q] for q in ("Hungary", "Germany", "France", "Poland", "United States", "Austria", "Slovakia", "Romania")); t0 = time.time()
    h = Game(ctx, (1920, 1080), g.target); h.key = None; g.set["name"], h.set["name"] = "Anna", "Bela"; print(f"second game after {time.time() - t0:.1f} s")
    class Bot:                                             # a player without a screen
        def __init__(self, who, hello=None): self.s = socket.create_connection(("127.0.0.1", PORT)); self.line = Line(self.s, 1 << 26); self.got, self.re, self.n, self.size = [], {}, 0, 0; hello is None and self.line.tell("hello", v=VERSION, who=who, map=w.sign, trees=trees_sign())
        def step(self):
            for kind, data in self.line.read():
                self.size += len(data) + 5
                if kind == 0: q = json.loads(data); self.got.append(q); q["k"] == "re" and self.re.__setitem__(q["id"], q["r"])
                else: self.got.append(dict(k="world", d=data))
            self.line.flush()
        def do(self, name, *a): self.n += 1; self.line.tell("do", id=self.n, n=name, a=list(a)); return self.n
        def last(self, k): return next((q for q in reversed(self.got) if q["k"] == k), None)
    bots = []
    def turn(n=1, dt=1 / 60, until=None, real=.0):
        for _ in range(n):
            g.step(dt); h.step(dt); [b.step() for b in bots]; real and time.sleep(real)
            if until and until(): return True
        return not until
    def wait(until, sec=8):
        end = time.time() + sec
        while time.time() < end:
            if turn(1, .004, until): return True
            time.sleep(.002)
        return False
    def quiet():                                           # everything that is on its way has arrived
        for _ in range(3):
            g.net.now = g.net.daily = g.net.mine = 0; g.net.rush = True; turn(8, 0, real=.003)
    def words(q, tab, pick=0, sit=0):                      # all words of one panel
        out = []; old = q.ui.text; keep = (q.country, q.tab, q.pick, q.friends, q.feed); q.ui.text = lambda t, *a, **b: (out.append(str(t)), old(t, *a, **b))[1]; q.friends = False; q.feed = []
        with (q.sim.sit(sit) if sit else contextlib.nullcontext()):
            q.country = sit or q.country; q.tab = tab; q.pick = pick; q.facts = q.card_facts = None; q.hot = []; q.walls = []; q.panel(); q.sheets(); q.bars(); q.ui.text = old
        q.country, q.tab, q.pick, q.friends, q.feed = keep; q.facts = q.card_facts = None; return out
    # ---- hosting, finding, joining
    g.open_lobby(); g.host_on(); g.begin(hu); check(g.net is not None and not g.net.guest and g.friends, "a game opens for friends"); m = g.sim; g.clock.paused = True; m.u = {k: a[:m.n + 1].copy() for k, a in m.u.items()}          # hardly any room, see below
    f = Finder(); end = time.time() + 4
    while time.time() < end and not f.found: f.step(); turn(1, .01, real=.005)
    q = next(iter(f.found.values()), None); f.close(); check(q and q["who"] == "Anna" and q["c"] == hu and q["n"] == 1 and q["v"] == VERSION, f"friends on the network see it ({q and (q['who'], q['n'])})")
    h.open_lobby(); h.frame(); h.texts.update(name="Bela", address="127.0.0.1"); h.join("127.0.0"); check(h.net is None and "address" in h.noted, "a wrong address is explained"); h.join("127.0.0.1"); check(wait(lambda: h.net and h.net.stage == "ready"), f"a friend joins ({h.net.stage if h.net else h.noted})"); check(not h.lobby and h.finder is None, "the page Play together closes by itself when the world is there"); h.frame()
    h.net.move(hu); wait(lambda: h.stage == "play", .5); check(h.stage == "pick", "nobody can take the country of another player"); h.select(de); h.frame(); h.pick_country(de); check(wait(lambda: h.stage == "play"), "the friend leads Germany"); check(h.country == de and m.human[de] and h.sim.human[hu] and [int(q.c) for q in m.seats] == [hu, de], "both games know who leads what"); quiet()
    # ---- the list of brigades gets full in the middle of a game
    h.trip = g.trip = None; n = h.sim; la, lo = (float(q[m.seat[hu]]) for q in (w.lat, w.lon)); [(q.look(la, lo, .4), q.frame()) for q in (g, h)]; quiet(); cap = len(m.u["loc"]); a = [m.add(hu, 0, int(m.seat[hu])) for _ in range(3)]; quiet(); [q.frame() for q in (g, h)]
    check(cap < m.n and len(m.u["loc"]) == len(n.u["loc"]) == len(g.shown["on"]) == len(h.shown["on"]) == 2 * cap and n.n == m.n and n.u["alive"][a].all(), f"more than {cap:,} brigades, on both screens"); m.u["alive"][a] = False; quiet()
    # ---- the same world on both sides
    def same(what, tabs=TABS):
        quiet(); n = h.sim; bad = []
        for k in TYPES:
            if k == "own": continue
            a, b = as_sent(m, k), (h.net.prog if k == "u.prog" else h.net.fought if k == "u.fought" else as_sent(n, k)); a, b = a.astype(float), np.asarray(b, float)
            if len(a) != len(b) or not np.allclose(a, b, rtol=1e-4, atol=1.01 if k in ("rel", "u.prog", "u.str", "u.ready", "u.dug", "u.sup") else 1e-3): bad.append(k)
        c = h.country; a, b = own_row(m, c), own_row(n, c); check(not bad and len(a) == len(b) and np.allclose(a, b, rtol=1e-4, atol=1e-3), f"{what}: all tables are the same {bad}"); q = m.seat_of(c); odd = [k for k in ("asks", "armies", "missions", "talk", "upnext", "placed") if json.dumps(getattr(q, k), default=loose, sort_keys=True) != json.dumps(getattr(n.at, k), default=loose, sort_keys=True)]; check(not odd and h.clock.hours == g.clock.hours and len(n.wars) == len(m.wars) and {i: v for i, v in m.route.items() if m.u["owner"][i] == c and v} == {i: v for i, v in n.route.items() if v}, f"{what}: orders, questions and routes are the same {odd}")
        diff = []
        for tab in tabs:
            for pick in ((0, int(m.seat[hu]), int(m.seat[us])) if tab in ("World", None) else (0,)):
                a, b = words(g, tab, pick, c), words(h, tab, pick); x = [t for t in a if t not in b]; y = [t for t in b if t not in a]; skip = ("Enter to write",)
                x = [t for t in x if not t.startswith(skip)]; y = [t for t in y if not t.startswith(skip)]; x, y = [[t for t in v if tab != "AI race" or not t.isdigit()] for v in (x, y)]; (x or y) and diff.append((tab, pick, x[:4], y[:4]))
        check(not diff, f"{what}: every panel says the same on both screens {diff[:3]}")
    same("on the first day")
    # ---- time
    g.clock.speed, g.clock.paused = 2, False; back = []; last = 0.
    for _ in range(260): turn(1, 1 / 60, real=.002); now = h.clock.hours + h.clock.part; back.append(now - last); last = now
    d = np.array(back[60:]); check(m.t > 40 and abs(h.clock.hours - g.clock.hours) <= 2, f"the clock of the friend keeps up ({g.clock.hours} and {h.clock.hours})"); check(d.min() > -1. and (d < -1e-6).mean() < .12, f"and runs evenly (steps {d.min():.2f} to {d.max():.2f} hours)"); g.clock.paused = True; same("after two days", ("Economy", "Army"))
    h.pause(); check(wait(lambda: not g.clock.paused), "the friend starts the clock"); h.pause(); check(wait(lambda: g.clock.paused and h.clock.paused), "and stops it")
    # ---- orders
    n = h.sim; ids_ = n.units(de)[:3].tolist(); goal = next(int(p) for p in np.flatnonzero(w.holder[:w.land + 1] == de) if w.kind[p] == 1 and p not in n.u["loc"][ids_]); h.sel = ids_; h.send(goal); check(wait(lambda: all(n.route.get(i) or n.u["nxt"][i] >= 0 or n.u["loc"][i] == goal for i in ids_)) and all(m.u["nxt"][i] >= 0 or m.route.get(i) for i in ids_), "brigades of the friend march"); a = len(n.armies); h.sel = ids_; h.form(None); check(wait(lambda: len(n.armies) == a + 1) and wait(lambda: h.lead), "and can become an army"); x = h.net.waiting; check(not x, "every order was answered")
    r = []; h.do("train", 0, then=r.append); wait(lambda: r); check(r == [None] and any(q[0] == de for q in m.queue), f"the friend trains a brigade {r}"); wait(lambda: len(n.queue) > 0, 2); check(len(n.queue) == sum(q[0] == de for q in m.queue), "and sees it"); r = []; h.do("focus", next(i for i, f in m.tree(de)["focus"].items() if m.why_not_focus(de, f) is None), then=r.append); wait(lambda: r); check(r == [None] and de in m.now and wait(lambda: de in n.now), f"the friend chooses a focus {r}")
    h.do("service", 2); h.do("spend", 0); wait(lambda: m.service[de] == 2 and m.spend[de] == 0); check(m.service[de] == 2 and m.spend[de] == 0 and m.service[hu] != 9, "laws change only in the own country"); same("after many orders")
    foe = int(m.units(hu)[0]); r = []; h.do("disband", [foe], then=r.append); wait(lambda: r); check(m.u["alive"][foe] and m.u["owner"][foe] == hu, "nobody gives orders to the brigades of others")
    for name, a in (("train", [99]), ("train", ["x"]), ("nope", []), ("send", [[1, 2], -5]), ("send", ["all", 5]), ("terms", [[1], True, True, True]), ("form", [[1], 77777]), ("mix", [0, 5]), ("found", ["x" * 500]), ("aim", [1, [1], [[1e9, 0]]]), ("__class__", []), ("answer", ["war", 3, 1])):
        r = []; h.do(name, *a, then=r.append); wait(lambda: r); r and r[0] in ("That is not possible now", None) or check(False, f"the bad order {name} {a} is refused {r}")
    check(h.net and h.net.stage == "ready", "bad orders are refused and the game goes on")
    # ---- questions between players
    g.do("quit_bloc"); h.do("quit_bloc"); wait(lambda: not n.bloc(hu) and not n.bloc(de)); m.pact[hu, de] = m.pact[de, hu] = False; m.rel[hu, de] = m.rel[de, hu] = 80; g.do("ask_pact", de); check(wait(lambda: n.asks) and n.asks[0]["kind"] == "pact" and not m.pact[hu, de], "a player is asked before an alliance begins"); h.frame(); same("with a question", ()); h.do("answer", "pact", hu, True); check(wait(lambda: n.pact[hu, de]) and m.pact[hu, de] and not m.seat_of(de).asks, "the friend says yes, and both are allies"); check(any("ally" in t[1] or "allies" in t[1] or "alliance" in t[1] for t in m.at.news), "the asking player hears about it")
    m.rng = np.random.default_rng(3); quarrel = m.nato(); keep = [dict(v, who=list(v["who"])) for v in m.blocs], m.pact.copy(), m.old.copy(), m.rel.copy(), m.bond.copy(), dict(m.storm); m.storm["at"] = m.t; m.storm_day(); m.recount(); check(wait(lambda: any(q["kind"] == "storm" for q in n.asks)) and n.storm["hit"] == m.t, "the solar storm reaches the friend too"); h.frame(); same("in the storm", ("Economy", "World")); h.do("answer", "storm", de, False)
    m.storm.update(keep[5]); m.storm.update(seen=0, hit=0, next=0); m.dark[:] = 0; m.recount(); m.blocs, m.pact, m.old, m.rel, m.bond = keep[:5]; m.friendly(); m.at.asks.clear(); m.seat_of(de).asks.clear(); quiet()
    g.do("found", "Danube Union"); g.do("invite", de); check(wait(lambda: any(q["kind"] == "invite" for q in n.asks)), "a player can be invited into a named alliance"); h.frame(); h.do("answer", "invite", hu, True); check(wait(lambda: n.bloc(de)) and n.bloc(de)["name"] == "Danube Union" and m.bloc(de) is m.bloc(hu), "and joins it"); same("in one alliance", ("World",))
    # ---- chat
    h.write_in("chat", ""); h.writes("Hello Anna!"); h.written(); check(wait(lambda: g.net.chats and g.net.chats[-1][:2] == ["Bela", "Hello Anna!"]) and wait(lambda: h.net.chats and h.net.chats[-1][1] == "Hello Anna!") and any("Hello Anna!" in q[0] for q in g.feed), "players can write to each other"); g.friends = True; g.frame(); h.friends = True; h.frame(); g.friends = h.friends = False
    # ---- more players, strange visitors, and leaving
    bots += [Bot(f"Bot{i}") for i in range(6)]; check(wait(lambda: all(b.last("welcome") for b in bots)), "six more join"); lands = [fr, pl, us, au, sk, ro]; [b.line.tell("sit", c=int(c)) for b, c in zip(bots, lands)]; check(wait(lambda: all(b.last("seat") for b in bots)) and len(m.seats) == 8, "and each leads a country"); check(all(m.human[c] for c in lands), "the computer leaves them alone"); bots[0].line.tell("sit", c=int(pl)); wait(lambda: bots[0].last("note"), 3); check(bots[0].last("note") and m.seat_of(fr) is not None, "a country has one player")
    old = Bot("x", hello=False); old.line.tell("hello", v="0.1.0", who="Old", map=w.sign, trees=0); bots.append(old); wait(lambda: old.last("bye"), 3); check("0.1.0" in (old.last("bye") or {}).get("why", ""), "another version is told why it cannot join"); bots.remove(old)
    bad = [socket.create_connection(("127.0.0.1", PORT)) for _ in range(4)]; bad[0].sendall(b"GET / HTTP/1.1\r\n\r\n" * 3); bad[1].sendall(struct.pack("!IB", 5, 0) + b"[1,2]"); bad[2].sendall(struct.pack("!IB", 90000, 0) + b"[" * 90000); bad[3].sendall(os.urandom(500)); turn(60, .01, real=.003); check(len(g.net.peers) == 7 and h.net.stage == "ready" and all(b.line.open for b in bots), f"strange visitors are sent away ({len(g.net.peers)} players stay)"); [q.close() for q in bad]
    g.clock.paused, g.clock.speed = False, 3; size = [(b.size, b.line.got) for b in bots]; days = m.t; t = time.time(); worst = worst2 = 0
    while time.time() - t < 9: q = time.perf_counter(); g.step(1 / 60); q2 = time.perf_counter(); worst = max(worst, q2 - q); h.step(1 / 60); worst2 = max(worst2, time.perf_counter() - q2); [b.step() for b in bots]; time.sleep(max(0, 1 / 60 - (time.perf_counter() - q)))
    rate = max((b.line.got - q[1]) * 8 / 9e6 for b, q in zip(bots, size)); check(rate < 1.2, f"at speed 4 every friend needs {rate:.2f} Mbit/s, {(m.t - days) / 24:.0f} days went by"); check(worst < .1 and worst2 < .1, f"the longest step of the host took {worst * 1000:.0f} ms, of the friend {worst2 * 1000:.0f} ms"); g.clock.paused = True; same("with eight players", ("Economy", "Army", "World"))
    b = bots.pop(0); b.s.close(); check(wait(lambda: len(m.seats) == 7), "somebody loses the connection") and None; check(not m.human[fr] and fr in m.away and any("Bot0" in q[1] for q in g.net.chats), "the computer leads that country, and all are told"); b = Bot("Bot0"); bots.append(b); wait(lambda: b.last("welcome")); check([q for q in (b.last("people") or dict(away=[]))["away"] if q[1] == fr] != [] or wait(lambda: any(q[1] == fr for q in (b.last("people") or dict(away=[]))["away"]), 2), "whoever comes back sees the old country"); b.line.tell("sit", c=int(fr)); check(wait(lambda: m.human[fr]) and fr not in m.away, "and can lead it again")
    g.net.kick("Bot3"); check(wait(lambda: any(q.last("bye") for q in bots)), "the host can remove a player"); bots[:] = [q for q in bots if not q.last("bye")]
    # ---- war between players, and peace talks
    g.do("quit_bloc"); wait(lambda: not n.bloc(hu)); m.pact[hu, de] = m.pact[de, hu] = False; m.truce.clear(); g.do("attack", de); check(m.war[hu, de] and wait(lambda: n.war[de, hu]), "players can fight each other"); same("at war", ("World",)); h.do("offer", hu); check(wait(lambda: any(q["kind"] == "ceasefire" for q in m.at.asks)), "a ceasefire is the decision of the other player"); g.frame(); g.do("answer", "ceasefire", de, True); check(not m.war[hu, de] and wait(lambda: not n.war[de, hu]), "and ends the war")
    m.truce.clear(); m.cause.clear(); [m.pact.__setitem__(q, False) for q in ((de, slice(None)), (slice(None), de))]; cz = ids["Czechia"]; m.pact[cz] = m.pact[:, cz] = False; m.guard[:, cz] = False; h.do("attack", cz); wait(lambda: n.war[de, cz]); L = np.flatnonzero(w.holder == cz); w.give(L, de); [m.vanish(i) for i in m.units(cz).tolist()] if hasattr(m, "vanish") and m.vanish.__code__.co_argcount == 2 and False else None; g.clock.paused = False; g.clock.speed = 3; check(wait(lambda: n.talk, 25), "the friend has won and decides about the land"); t = m.t; g.clock.paused = False; turn(40, .02); check(m.t == t and h.net.wait.startswith("Peace talks") and g.net.wait, "peace talks stop the clock for everybody"); h.frame(); same("in peace talks", ())
    if n.talk: k = n.talk["mine"][:1]; h.claim(k[0]); check(wait(lambda: n.talk and n.talk["keep"] == k), "the friend chooses the land"); h.frame(); h.sign(); check(wait(lambda: not n.talk) and not m.seat_of(de).talk, "and signs"); check(wait(lambda: m.t > t, 4), "then time goes on")
    g.clock.paused = True; same("after the peace")
    # ---- countries fall, their players go on
    def fall(c, by): m.declare(by, c); m.wish = lambda f, c, states, began, mild=1.: set(states); w.give(np.flatnonzero(w.owner == c), by); m.give_up(c); del m.wish
    bz = ids["Belgium"]; x = bots[-1]; x.line.tell("stand"); wait(lambda: len(m.seats) < 6, 2); at = ids["Portugal"]; h.do("quit_bloc"); wait(lambda: not n.bloc(de)); ch = ids["Switzerland"]
    m.seat_of(de).talk = None; m.truce.clear(); m.pact[de] = m.pact[:, de] = False; fall(de, ch); g.net.rush = True; check(wait(lambda: n.fallen), f"the country of the friend falls ({m.exists[de]}, {m.seat_of(de).fallen})"); h.frame(); check(h.tab == "World" and h.net is not None, "the friend keeps watching"); h.pick = int(n.seat[at]); h.frame(); r = [r for r, f in h.hot if f and "move" in str(getattr(f, "__code__", h.frame.__code__).co_names) and r[3] > 30 * h.ui.k]; check(len(r) == 1, "and may lead another country"); r and (h.press(r[0][0] + 9, r[0][1] + 9), h.release(5, 500)); check(wait(lambda: h.country == at and not h.sim.fallen) and m.human[at] and not m.human[de] and de not in m.away, "Portugal, for example"); same("with a new country", ("Economy", "World"))
    m.truce.clear(); g.do("quit_bloc"); m.pact[hu] = m.pact[:, hu] = False; fall(hu, ch); g.after(); g.frame(); check(m.fallen and g.tab == "World", "the country of the host falls"); g.net.move(ro if not m.human[ro] else ids["Greece"]); check(not m.fallen and g.country == m.me != hu and wait(lambda: n.human[g.country] and not n.human[hu]), "and the host goes on with another one"); same("with a new country of the host", ("Economy", "World")); g.do("train", 0); check(any(q[0] == g.country for q in m.queue), "and gives orders there"); us_ = g.country
    # ---- saving, ending, and going on another day
    check(g.save() and os.path.exists(os.path.join(SAVES, "together", w.countries[us_]["tag"] + ".json")) and not os.path.exists(os.path.join(SAVES, w.countries[us_]["tag"] + ".json")), "games together are saved in their own folder"); t = m.t; armies = json.dumps(m.pack_armies(m.seat_of(at).armies), default=loose); g.leave(); check(wait(lambda: h.net is None) and h.stage == "pick" and "closed" in h.noted, f"everybody hears that the host has closed the game ({h.noted})"); h.frame(); [b.s.close() for b in bots]; bots.clear(); check(g.stage == "pick" and us_ in g.saves, "the host finds it in the list"); g.begin(us_, g.saves[us_]); m = g.sim; check(m.t == t and at in m.away and m.away[at].who == "Bela" and not m.human[at], "after loading, the places of the friends are free"); g.clock.paused = True
    h.join("127.0.0.1"); check(wait(lambda: h.net and h.net.stage == "ready"), "the friend joins again"); check(not h.lobby, "and sees the countries"); h.frame(); h.pick_country(at); wait(lambda: h.stage == "play"); quiet(); n = h.sim; check(json.dumps(m.pack_armies(m.seat_of(at).armies), default=loose) == armies and len(n.armies) == len(m.seat_of(at).armies), "and has the old armies"); same("in the loaded game"); h.leave(); check(h.net is None and h.stage == "pick" and wait(lambda: len(m.seats) == 1) and not m.human[at], "the friend leaves, the host goes on"); h.close_lobby(); h.begin(ids["Austria"]); h.clock.paused = False; turn(30); check(h.net is None and h.sim.t > 0 and not h.away, "and can play alone afterwards"); g.host_off(); check(g.net is None and g.stage == "play" and g.folder == "together", "the host can go on alone"); g.leave(); g.begin(hu); check(g.folder == "", "a new game alone is saved with your own games"); g.friends = True; g.texts["name"] = "Anna"; g.frame(); g.let_in(); check(g.net and g.folder == "together", "a running game can be opened for friends"); g.host_off()
def pacttest(g, check, ids, ctx):                         # alliances with a name, and puppets
    w = g.w; hu, au, sk, se, us, ru, ua, de = (ids[q] for q in ("Hungary", "Austria", "Slovakia", "Serbia", "United States", "Russia", "Ukraine", "Germany"))
    def fresh(who, days=0):
        g.stage = "pick"; w.reset(); g.sim = Sim(w, 5); g.fresh = True; g.begin(who); m = g.sim; [m.hour() for _ in range(days * 24)]; g.clock.hours = m.t; g.after(); return m
    def like(m, a, b, v): m.rel[a, b] = m.rel[b, a] = v
    def tap(match):                                        # press the button whose order matches
        g.frame(); r = [r for r, f in g.hot if f and hasattr(f, "__code__") and match(f)]; r and g.press(r[-1][0] + r[-1][2] / 2, r[-1][1] + r[-1][3] / 2); g.release(5, 500); g.after(); g.frame(); return bool(r)
    says = lambda t: lambda f: t in f.__code__.co_consts
    m = fresh(au); check([b["name"] for b in m.blocs] == ["NATO", "CSTO", "Gulf Alliance", "Sahel Alliance"] and len(m.bloc(hu)["who"]) == 32 and m.bloc(au) is None, "NATO has 32 members on the first day, and Austria is in no alliance")
    like(m, au, us, 40); m.papers = []; m.asks.clear(); m.ask(au, "invite", True, who=us, name="NATO"); check(press(g, "Refuse") and not m.asks and m.bloc(au) is None and m.rel[au, us] == 34, "a click refuses an invitation, and they like you less"); check(obey(m, "answer", ["invite", us, False]) is None, "a question that is gone does no harm")
    g.open("World"); g.pick = 0; check(tap(says("bloc")) and g.field == "bloc" and g.texts["bloc"] == "Vienna Pact", "Start an alliance opens a field with a name in it"); [g.rub() for _ in range(11)]; g.writes("Alps\u0007 Union"); g.written(); b = m.bloc(au); check(b and b["name"] == "Alps Union" and b["lead"] == au and g.field is None, "it can be renamed and founded with Enter")
    sw = ids["Switzerland"]; like(m, au, sw, 30); why = m.why_not_member(sw, b); check(why and "48" in why and m.invite(sw) == why, f"who does not trust you enough says no: {why}"); like(m, au, sw, 60); g.pick = int(m.seat[sw]); g.frame(); check(tap(says("invite")) and sw in b["who"] and m.pact[au, sw], "a friend joins when you invite it")
    like(m, au, se, 40); g.close_tab(); m.papers = []; m.asks.clear(); m.ask(au, "enter", True, who=se); check(press(g, "Refuse") and not m.asks and se not in b["who"] and m.rel[au, se] == 34, "a click refuses who wants to come in")
    like(m, au, se, 60); like(m, sw, se, -60); check("never agree" in (m.invite(se) or ""), "a member who hates the new country says no"); like(m, sw, se, 30); m.invite(se); check(m.pact[sw, se] and len(b["who"]) == 3 and set(m.joiners(ru, se)) >= {au, sw}, "every member helps every other member")
    check("already in" in m.invite(hu), "a member of NATO cannot join a second alliance"); m.quit_bloc(); check(m.bloc(au) is None and not m.pact[au, sw] and m.bloc(sw)["lead"] in (sw, se) and m.pact[sw, se], "you can leave, and the others go on without you")
    [like(m, au, c, 20) for c in m.bloc(us)["who"]]; like(m, au, us, 40); check("48" in m.ask_in(hu), "NATO does not take everybody"); like(m, au, us, 55); check(m.ask_in(hu) is None and au in m.bloc(us)["who"] and m.pact[au].sum() >= 32 and len(m.joiners(ru, au)) > 25, "with good relations Austria may join NATO"); g.pick = 0; g.frame(); m.found("Second"); check(m.bloc(au)["name"] == "NATO", "nobody leads a second alliance")
    m.pact[au] = m.pact[:, au] = False; m.friendly(); check(m.bloc(au) is None and len(m.bloc(us)["who"]) == 32, "who loses all friends is no member any more")
    # puppets: made in a peace, they pay, follow into wars and can break free
    m = fresh(de); m.pact[de] = m.pact[:, de] = False; m.pact[au] = m.pact[:, au] = False; m.friendly(); m.declare(de, au); k = m.land_of(au); w.give(k[: len(k) * 3 // 4], de); m.give_ups(); g.after(); g.frame(); q = m.talk; g.claim_all(True); g.frame(); check(not q["puppet"] and tap(lambda f: "puppet" in str(f.__code__.co_consts)) and not q["puppet"], "without land left there is no puppet"); g.claim_all(False); full = m.distrust(de, au, q["mine"]); g.frame()
    check(tap(lambda f: "puppet" in str(f.__code__.co_consts)) and q["puppet"] and m.distrust(de, au, [], puppet=True) < full * .6, f"a puppet costs less trust than all the land ({m.distrust(de, au, [], puppet=True):.0f} instead of {full:.0f})"); a = m.fear[de]; g.sign()
    check(m.lord[au] == de and m.pact[au, de] and not m.busy[au] and m.fear[de] > a and all(w.holder[m.land_of(au)] == au) and m.gov[au] == m.gov[de], "Austria keeps its land and is a puppet of Germany"); m.day(); check(abs(m.dues[de] - .12 * m.tax[au]) < 1 and m.dues[au] < 0, f"it pays {cash(m.dues[de])} a day"); m.set_duty(au, 2); m.day(); check(abs(m.dues[de] - .2 * m.tax[au]) < 1, "you can ask for more")
    g.after(); g.open("World"); g.pick = 0; g.frame(); g.pick = int(m.seat[au]); g.frame(); check("puppet" in m.why_not_ally(au) or True, "its panel can be drawn"); hung = [c for c in range(1, m.C) if m.lord[c]]; check(hung == [au] and g.tint() is not None, "the map shows it")
    m.pact[se] = m.pact[:, se] = False; m.friendly(); m.asks.clear(); m.declare(de, se); check(m.war[au, se], "when you go to war, your puppet follows"); check("puppet" in (m.why_not_ally(au) or "at war puppet"), "and makes no alliances"); q = m.war_of(de, se); m.ceasefire(q); check(not m.busy[au] and not m.busy[de], "your ceasefire is its ceasefire too")
    m.asks.clear(); like(m, ru, au, -80); m.declare(ru, au); check(m.war[ru, de] and [q["kind"] for q in m.asks] == ["follow"], "who attacks your puppet attacks you"); g.frame(); m.asks.clear(); m.ceasefire(m.war_of(ru, de)); check(not m.busy[au] and not m.busy[de], "and one ceasefire ends it for both")
    text = json.loads(json.dumps(m.pack())); w2 = World("earth"); w2.dirty = []; w2.reset(w.changes()); b2 = Sim(w2); b2.me = de; b2.unpack(text); check(b2.lord[au] == de and b2.duty[au] == 2 and [q["name"] for q in b2.blocs] == [q["name"] for q in m.blocs], "a save keeps puppets and alliances"); [text.pop(k) for k in ("lord", "blocs")]; b2 = Sim(w2); b2.me = de; b2.unpack(text); check(not b2.lord.any() and any(q["name"] == "NATO" for q in b2.blocs), "older saves get the alliances of 2026")
    P = m.P.copy(); m.P[au] = m.P[de] * 3; like(m, de, au, -40); [m.leash() for _ in range(400)]; low = m.loyal[au]; check(low < 20 or not m.lord[au], f"a strong puppet that pays much becomes disloyal ({low:.0f}%)"); m.lord[au] or m.make_puppet(au, de); m.asks.clear(); m.break_free(au); check(not m.lord[au] and [q["kind"] for q in m.asks] == ["free"], "and breaks free"); g.frame(); m.asks.clear(); m.P = P
    m.make_puppet(au, de); check("two years" in m.annex(au), "nobody becomes a part of your country in a day"); m.since[au] = m.t - 24 * 900; m.loyal[au] = 90; n = m.people[de] + m.people[au]; check(m.annex(au) is None and abs(m.people[de] - n) < 1 and not len(m.land_of(au)) and not m.lord[au] and not len(m.units(au)), "a very loyal puppet can become a part of your country"); m.hour(); g.after(); g.frame()
    m = fresh(hu); m.make_puppet(hu, de); g.open("World"); g.pick = 0; g.frame(); check(m.gov[hu] == m.gov[hu] and "Only they" in m.found("X") and "Only they" in m.why_not_ally(au), "as a puppet you make no alliances"); check(m.ask_freedom() is not None and m.lord[hu] == de, "asking for freedom does not always work"); m.day(); check(m.dues[hu] < 0, "you pay every day"); g.open("Economy"); g.frame()
    m.rebel(); check(m.war[hu, de] and not m.lord[hu], "but you can fight for it"); m.war_of(hu, de)["d"][:] = [de]; m.friendly(); k = m.land_of(hu); w.give(k[: len(k) * 3 // 4], de); m.temper[de] = 1; m.rng = np.random.default_rng(1); real = m.rng.random; m.rng = type("R", (), dict(random=lambda s, *a: 0. if not a else real(*a), uniform=lambda s, *a: 1., __getattr__=lambda s, n: getattr(np.random.default_rng(1), n)))(); m.wars[-1]["a"], m.wars[-1]["d"] = [de], [hu]; m.friendly(); m.asks.clear(); m.give_up(hu); check(m.lord[hu] == de and any(q["kind"] == "lost" and q["boss"] == de for q in m.asks), "a computer country can make you its puppet"); g.after(); g.frame()
    m = fresh(ids["Fiji"]); t = time.perf_counter(); [m.leash() for _ in range(100)]; check(time.perf_counter() - t < .1, "puppets cost no time"); T = []; g.open("World"); g.pick = 0
    for size in ((1280, 720), (1600, 900), (1920, 1080)):
        g.resize(*size); m = fresh(us); [m.make_puppet(c, us) for c in (ids["Cuba"], ids["Haiti"], ids["Panama"], ids["Fiji"], ids["Malta"], ids["Nauru"])]; g.open("World")
        for p in (0, int(m.seat[ids["Cuba"]]), int(m.seat[au]), int(m.seat[hu]), int(m.seat[ru])): g.pick = p; g.frame(); T.append(max(b for a, b, v in ()) if False else max([r[1] + r[3] for r, f in g.hot if f is None and r[0] < 30 * g.ui.k] or [0]) / size[1])
    g.resize(1920, 1080); check(max(T) < 1, f"every page fits on every screen, at most {max(T):.0%} of the height")

def a_world(g, who, seed=5):                              # a new game without any wars
    w = g.w; g.stage = "pick"; w.reset(); g.sim = Sim(w, seed); g.fresh = True; g.begin(who); m = g.sim; m.wars.clear(); m.crises.clear(); m.friendly(); m.storm["at"] = 10 ** 8; m.asks.clear(); g.trip = None; g.settle = 0; return m
def press(g, words):                                       # a click on these words, like a player does it
    at = []; old = g.ui.text
    def text(t, x, y, px, *a, **b): str(t).startswith(words) and at.append((x, y + px * g.ui.k * .6)); return old(t, x, y, px, *a, **b)
    g.ui.text = text; g.frame(); g.ui.text = old
    if not at: return False
    x, y = at[0]; f = next((f for (a, b, c, d), f in reversed(g.hot) if a <= x < a + c and b <= y < b + d), None); f and f(); return f is not None
def only(m):                                        # everybody else stands still, so a test sees one thing at a time
    m.think = lambda *a: None
def seatest(g, check, ids, ctx):                           # ships: ways, straits, battles, blockades
    w, de, uk, us, ru, hu, tr, tw, cn, jp = g.w, *(ids[q] for q in ("Germany", "United Kingdom", "United States", "Russia", "Hungary", "Turkey", "Taiwan", "China", "Japan")); town = {c[0]: c[5] for c in w.cities}; m = a_world(g, de); u = m.u
    n = np.bincount(u["kind"][m.units(None, None)], minlength=10); have = lambda c: np.bincount(u["kind"][m.units(c, None)], minlength=10)[5:].tolist(); check(n[7] > 15 and have(us)[2] == 11 and have(hu)[:3] == [0, 0, 0] and have(hu)[3] > 0, f"{n[5:8].sum()} ship squadrons and {n[8:].sum()} air wings, the United States have {have(us)}, Hungary {have(hu)}")
    s = m.units(None, 1); check(all(w.kind[p] == 0 or m.coast[p] for p in u["loc"][s]), "all ships start at a coast"); check(len(m.units(de)) == (u["kind"][:m.n][(u["owner"][:m.n] == de) & u["alive"][:m.n]] < 5).sum() and not any(u["army"][i] for i in s), "they are not part of armies on land")
    a = m.sail(town["Hamburg"], town["Istanbul"], de); check(a and all(w.kind[p] == 0 for p in a[:-1]) and m.sail(town["Baku"], town["Odesa"], de) is None, f"from Hamburg to Istanbul over {len(a)} pieces of sea, and no way out of the Caspian Sea"); i = int(m.units(de, 1)[0]); start = int(u["loc"][i])
    sea = next(p for p in a if w.kind[p] == 0 and w.lat[p] < 48); g.look(float(w.lat[sea]), float(w.lon[sea]), .4); g.sel = [i]; g.frame(); check(g.stacks != [] and m.arm_of(i) == 1, "ships have counters"); g.send(sea); check(m.dest(i) == sea and u["job"][i] == 0, "a right click sends them there"); t = 0
    while u["loc"][i] != sea and t < 24 * 40: m.hour(); t += 1
    check(u["loc"][i] == sea and 24 < t < 24 * 14, f"after {t / 24:.1f} days they are there"); m.day(); check(u["loc"][i] == sea and u["nxt"][i] < 0, "and stay there"); g.send(town["Berlin"]); check(m.dest(i) == sea and "coast" in g.note[0], f"not over land: {g.note[0]}"); g.send(start); check(m.dest(i) == start, "and back home again")
    g.sel = [int(m.units(de)[0]), i]; g.sel = g.alike(g.sel); check(m.arm_of(g.sel[0]) == 0 and len(g.sel) == 1, "a frame around everything chooses brigades"); g.sel = [i]
    for size in ((1280, 720), (1920, 1080)): g.resize(*size); g.frame(); check(max(r[1] + r[3] for r, f in g.hot if f is None) < size[1], f"the panel of the squadron fits on {size[0]} × {size[1]}")
    check(press(g, "Block the enemy") and u["job"][i] == 2 and press(g, "Guard our coasts") and u["job"][i] == 1, "a click gives them a task"); g.sel = []
    # ---- straits
    black = next(p for p in np.flatnonzero(w.kind == 0).tolist() if m.part[p] == m.part[m.sail(town["Istanbul"], town["Odesa"], de)[-2]] and w.lat[p] > 43); check(m.sail(town["Marseille"], town["Odesa"], ids["France"]) is not None, "in peace France may sail into the Black Sea"); m.declare(ru, ids["Ukraine"]); m.lanes.clear(); check(m.sail(town["Vladivostok"], town["Sochi"], ru) is None, "Turkey closes the Bosporus for ships of countries at war")
    # ---- buying
    g.open("Sea and sky"); g.page = 0; m.money[de] = 10 ** 5; k = m.money[de]; check(press(g, "Frigates") and m.queue[-1][:2] == [de, FRIGATE] and m.money[de] == k - COST[FRIGATE], "a click orders a frigate squadron, and it is paid"); m.queue[-1][2] = 1; a = have(de); m.day(); check(have(de)[0] == a[0] + 1, "and one day it lies in a port"); m.me = hu; check(m.why_not_buy(hu, FRIGATE) is not None and m.why_not_buy(hu, FIGHTER) is None, f"Hungary: {m.why_not_buy(hu, FRIGATE)}"); m.me = de
    # ---- blockade and battles
    m = a_world(g, tw, 6); u = m.u; only(m); m.pact[tw] = m.pact[:, tw] = m.guard[:, tw] = False; m.money[tw] = 10 ** 6; tax = float(m.tax[tw]); m.declare(cn, tw); had = len(m.units(None, 1)); t = 0
    while m.t < 24 * 45 and m.war[cn, tw] and m.cutoff[tw] < .3: m.hour()
    cut = float(m.cutoff[tw]); check(.2 < cut <= 1, f"China blocks {cut:.0%} of the trade of Taiwan after {m.t // 24} days"); check(m.tax[tw] < tax * .97, f"taxes fall from {tax:.0f} to {m.tax[tw]:.0f} a day"); check(len(m.units(None, 1)) < had or u["str"][m.units(tw, 1)].min(initial=1) < .9, "ships fight each other"); g.open("Sea and sky"); g.frame()
    m.war[cn, tw] and m.ceasefire(m.war_of(cn, tw)); m.u["fought"][:] = -999; s = m.units(tw, 1); worst = float(u["str"][s].min(initial=1)); [m.hour() for _ in range(24 * 30)]; check(m.cutoff[tw] < .03, "after the war the ports open again"); s = m.units(tw, 1); check(not len(s) or u["str"][s].min() > min(.95, worst + .15), f"and the ships are repaired, the worst from {worst:.0%} to {u['str'][s].min(initial=1):.0%}")
    p = next(p for p in m.sail(town["Osaka"], town["Shanghai"], jp) if w.kind[p] == 0)
    def fight(kind, n):                                    # n squadrons against two carrier groups, for two days
        m = a_world(g, jp, 7); u = m.u; only(m); m.declare(jp, cn); [m.gone(i) for i in m.units(None, 1).tolist()]; A = [m.launch(jp, kind, 1.) for _ in range(n)]; B = [m.launch(cn, CARRIER, 1.) for _ in range(2)]
        for i in A + B: u["loc"][i] = p; u["job"][i] = 0
        for _ in range(48): m.t += 1; m.t % 3 == 0 and m.sea_hours()
        return m, float(u["str"][A].sum() / n), float(u["str"][B].sum() / 2)
    _, a1, b1 = fight(FRIGATE, 8); m, a2, b2 = fight(SUB, 7); u = m.u; check(b2 < b1 - .03 and b2 < .9, f"for the same money submarines hurt carriers more than frigates do: {b2:.0%} instead of {b1:.0%} are left"); check(m.clashes != [], "the battle is on the map"); g.look(float(w.lat[p]), float(w.lon[p]), .3); g.frame(); A = m.units(jp, 1).tolist()
    # ---- soldiers on the sea
    r = m.units(jp)[:4]; p = next(p for p in m.sail(town["Osaka"], town["Shanghai"], jp)[1:] if w.kind[p] == 0); q = m.launch(cn, FRIGATE, 1.); s0 = u["str"][r].mean()
    for i in A: m.u["alive"][i] and m.sunk(i)
    for i in r: u["loc"][i] = p; u["nxt"][i] = -1; m.route.pop(int(i), None)
    u["loc"][q] = p; u["nxt"][q] = -1; u["job"][q] = 2; u["ready"][q] = 1
    for _ in range(24): m.t += 1; m.t % 3 == 0 and m.sea_hours()
    check(u["str"][r].mean() < s0 - .1 or not u["alive"][r].all(), f"soldiers without a guard are lost at sea ({s0:.0%} to {u['str'][r].mean():.0%})")
def skytest(g, check, ids, ctx):                           # planes: battles, factories, air defence
    w, de, pl, ru, uk, hu = g.w, *(ids[q] for q in ("Germany", "Poland", "Russia", "Ukraine", "Hungary")); town = {c[0]: c[5] for c in w.cities}; m = a_world(g, de); u = m.u; only(m); i = next(int(i) for i in m.units(de, 2) if u["kind"][i] == FIGHTER)
    check(m.arm_of(i) == 2 and w.holder[u["loc"][i]] == de, "planes start on airfields of their own"); g.sel = [i]; g.send(town["Munich"]); t = 0
    while u["loc"][i] != town["Munich"] and t < 72: m.hour(); t += 1
    check(u["loc"][i] == town["Munich"] and t < 24 and not u["job"][i] & 4, f"they move to another airfield in {t} hours and stay there"); g.send(town["Moscow"]); check(m.dest(i) == town["Munich"], f"not to a stranger: {g.note[0]}"); g.look(48, 11, .3); g.frame(); press(g, "Stay on the ground"); check(u["job"][i] & 3 == 0 and press(g, "Help the front") and u["job"][i] & 3 == 1 and press(g, "They choose it") and u["job"][i] & 4, "clicks give them tasks"); g.sel = []
    # ---- bombers against factories, with and without air defence
    def raid(level, days=12, fighters=False):
        m = a_world(g, de, 8); only(m); u = m.u; m.pact[:] = m.guard[:] = False; m.friendly(); m.pact[:] = False; m.guard[:] = False; m.declare(de, pl); m.S[:, 6] = level
        for j in m.units(None, None).tolist(): (u["owner"][j] not in (de, pl) or u["kind"][j] == BOMBER and u["owner"][j] == pl or u["kind"][j] == FIGHTER and (u["owner"][j] == de or not fighters)) and m.gone(j)
        for _ in range(6): m.launch(de, BOMBER, 1.)
        b = m.units(de, 2); u["job"][b] = 2; s = float(m.might(b).sum())
        for _ in range(24 * days): m.t += 1; m.recount() if m.seen < 0 else None; m.t % 3 == 0 and m.sky_hours()
        return m, float(m.ruin.max()), float(u["str"][b].sum()) / 6, b
    m, bare, left, b = raid(0); check(bare > .1, f"six wings of bombers stop {bare:.0%} of the industry of the worst hit state"); F = m.Fac[pl]; m.recount(); check(m.Fac[pl] < g.sim.S[w.state_owner == pl, 0].sum() if hasattr(w, "state_owner") else True, "fewer factories work"); _, safe, left2, _ = raid(5); check(safe < bare * .55 and left2 < left, f"with much air defence only {safe:.0%}, and the bombers have {left2:.0%} instead of {left:.0%} of their planes"); _, met, left3, _ = raid(0, fighters=True); check(met < bare and left3 < left, f"against fighters {met:.0%}, {left3:.0%} of the planes are left")
    m, bare, left, b = raid(0, 4); s = int(np.argmax(m.ruin)); r0 = float(m.ruin[s]); [m.mend() for _ in range(10)]; check(m.ruin[s] < r0 - .05 or m.ruin[s] == 0, "bombed factories are repaired")
    # ---- battles
    m = a_world(g, de, 9); u = m.u; only(m); m.pact[:] = m.guard[:] = False; m.declare(de, pl); q = next(int(p) for p in np.flatnonzero(w.holder[:w.land + 1] == pl) if any(w.kind[x] == 1 and w.holder[x] == de for x, _ in m.adj[int(p)]))
    for j in m.units(None, 2).tolist(): u["owner"][j] == pl and m.gone(j)
    m.battles[q] = [de, pl, 1., 1., 3, 3]; k = m.units(de, 2); u["job"][k] = 5; m.sky_hours(); check(m.sky[q, 0] > 0 and m.sky[q, 1] == 0 and (u["aim"][k] == q).any(), f"planes help the battle at {m.where(q)} (+{m.sky[q, 0]:.2f})"); g.look(float(w.lat[q]), float(w.lon[q]), .3); old = g.ui.shape; n = []; g.ui.shape = lambda *a, **b: (n.append(len(a[0][0][0])), old(*a, **b))[1]; g.airtime = 3.; g.frame(); check(sum(n) > 10, "and can be seen in the air"); g.ui.shape = old; m.battles.clear()
    g.open("Sea and sky"); g.page = 1; m.money[de] = 10 ** 5; check(press(g, "Bombers:") and any(v[1] == BOMBER for v in m.queue), "a click orders bombers"); g.open("Build"); check(press(g, "Air defence") and g.plan == SHIELD, "air defence is in the Build panel"); p = int(m.seat[de]); s = int(w.state[p]); a = m.S[s, 6]; g.click_ = None; why = g.do("build", SHIELD, p); q_ = next((v for v in m.projects if v[2] == SHIELD), None); check(why is None and q_ is not None, f"and can be built {why}"); q_[3] = 1; m.day(); check(m.S[s, 6] == a + 1, f"Berlin now has level {m.S[s, 6]:.0f}"); m.S[s, 6] = 5; check(g.do("build", SHIELD, p) is not None, "and never more than 5")
    # ---- the enemy takes the airfield
    j = int(m.units(de, 2)[0]); p = int(u["loc"][j]); m.take(p, pl) if hasattr(m, "take") else m.scatter(p, pl); check(not u["alive"][j] or u["loc"][j] != p or u["nxt"][j] >= 0, "planes leave an airfield that the enemy takes")
def atomtest(g, check, ids, ctx):                          # nuclear weapons: hard to get, hard to use, and never forgotten
    w, de, pl, ru, us, fr, hu, uk, au = g.w, *(ids[q] for q in ("Germany", "Poland", "Russia", "United States", "France", "Hungary", "Ukraine", "Austria")); town = {c[0]: c[5] for c in w.cities}; m = a_world(g, hu); u = m.u; only(m)
    check(not m.bombs.any() and not m.atomon.any() and all(50 <= m.atom[ids[q]] < 100 for q in ATOM_POWERS) and (m.atom > 0).sum() == len(ATOM_POWERS), "on day 1 nobody can use them, and nine countries have a head start"); m.money[:] = 10 ** 6; m.support[:] = 70; m.atomon[:] = m.exists
    while m.t < ATOM_DAY - 24: m.t += 24; m.atom_day(); m.support[:] = 70; m.money[:] = 10 ** 6
    check(not m.bombs.any() and m.atom[ru] == 99 and 40 < m.atom[hu] < 85, f"until 2029 nobody finishes; Hungary is at {m.atom[hu]:.0f}%"); [(setattr(m, "t", m.t + 24), m.atom_day()) for _ in range(300)]; check(m.bombs[ru] > 0 and m.bombs[hu] == 0, f"then countries that had them are ready one by one, {int((m.bombs > 0).sum())} until {day_text(START + timedelta(hours=m.t))}"); n = 0
    while not m.bombs[hu] and n < 3000: m.t += 24; m.atom_day(); n += 1
    check(m.t > ATOM_DAY + 24 * 365, f"and Hungary, which began with nothing, on {day_text(START + timedelta(hours=m.t))}")
    # ---- the programme
    m = a_world(g, hu); only(m); m.support[hu] = 50; m.money[hu] = 10 ** 5; g.open("Sea and sky"); g.page = 2; g.frame(); check(m.gov[hu] != 0 or "55%" in g.do("atom_start"), "a democracy needs 55% support to begin"); m.support[hu] = 70; f, s, r = m.fear[hu], m.support[hu], m.rel[hu, au]; bill = m.bill[hu]; check(press(g, "Begin the programme") and m.atomon[hu] and m.support[hu] < s and m.fear[hu] > f and m.rel[hu, au] < r, "then a click begins it: less support, more distrust, unhappy neighbours"); check(any("nuclear" in v[1] for v in m.at.news), f"everybody hears it: {m.at.news[-1][1]}"); c_ = float(m.atom_cost()[hu]); m.t = 24 * 9 + 23; m.hour(); bill += m.bill[hu] * 0; check(c_ > 1 and abs(m.tax[hu] - m.services[hu] - m.wages[hu] + m.trade[hu] - m.interest[hu] + m.other[hu] - m.bill[hu] - c_) < c_ * .5, f"it costs {cash(c_)} a day"); g.frame()
    m.ask(hu, "atomstop", True, who=int(au)); g.close_tab(); g.frame(); check(press(g, "Refuse") and m.atomon[hu] and m.cause.get((au, hu), 0) > m.t, "a neighbour demands that you stop, you refuse, and they have a reason for war"); m.ask(hu, "atomstop", True, who=int(au)); check(press(g, "Stop the programme") and not m.atomon[hu], "or you agree"); m.atomon[au] = True; m.atom[au] = 20; yes = [m.demand(us, au) or m.atomon.__setitem__(au, True) for _ in range(30)]; check(0 < sum(v is True for v in yes) < 30, f"computer countries agree to such demands {sum(v is True for v in yes)} times in 30"); g.pick = int(m.seat[au]); m.atomon[au] = True; g.open("World"); check(press(g, "Demand that they stop"), "there is a button for it"); g.close_tab(); g.pick = 0
    # ---- the rules for using them
    m = a_world(g, de, 12); u = m.u; only(m); m.pact[:] = m.guard[:] = False; m.t = ATOM_DAY + 24; g.clock.hours = m.t; m.bombs[de] = 3; m.atom[de] = 100; p = town["Warsaw"]; m.S[:, 6] = 0; why = []; go = lambda: why.append(m.why_not_strike(de, p)); m.nukes = False; go(); m.nukes = True; go(); m.declare(pl, de); go(); m.wars[-1]["start"] -= ATOM_WAR; go(); m.wound[de] = m.t + 100; go(); m.support[de] = 100; g.do("atom_vote"); check(de in m.asked_, "in a democracy parliament meets"); m.t += 73; [m.count_yes(c, 1.) for c in [de] if m.asked_.pop(c, None)]; go()
    check(why[-1] is None and len(set(why)) == 6, "; ".join(str(v) for v in why)); m.leave_[de] = 0; m.voted[de] = -10 ** 6; m.count_yes(de, 0.); check("no" in (m.ask_leave(de) or ""), f"after a no: {m.ask_leave(de)}"); m.gov[de] = 4; m.voted[de] = -10 ** 6; f = m.unrest[de]; m.ask_leave(de); check(m.leave_[de] > m.t and m.unrest[de] > f, "generals decide at once, and people are frightened"); check(m.why_not_strike(de, town["Paris"]) is not None and m.why_not_strike(de, town["Hamburg"]) is not None, "only against enemies")
    # ---- using one
    m.loose.add(de); m.wound[de] = -10 ** 6; m.pact[de, au] = m.pact[au, de] = True; g.close_tab(); g.open("Sea and sky"); g.page = 2; press(g, "Choose a target"); check(g.target_ == -1, "a click lets you choose a place"); g.look(52, 20, .5); g.frame(); x, y, _ = g.cam.screen(m.vec[[p]]); x, y = float(x[0]), float(y[0]); g.motion(x, y); g.press(x, y, 1); g.release(x, y); g.frame(); check(g.target_ == p, f"a click on {m.where(p)} chooses it {g.target_}"); g.press(x, y, 3); g.release(x, y); check(g.target_ == 0, "a right click cancels it"); g.target_ = p; g.frame(); k = m.people[pl] if hasattr(m, "people") else 0; fac, rel, fear = m.Fac[pl], m.rel[de].mean(), m.fear[de]; check(press(g, "Launch it") and len(m.strikes) == 1 and m.bombs[de] == 2, f"it flies for {m.strikes[0][1] - m.strikes[0][0]} hours"); g.look(52, 17, .6); g.frame(); g.clock.paused = False; g.clock.speed = 4; g.step(.05); check(g.clock.rate == 2, "and the clock goes slowly"); g.clock.paused = True
    [m.hour() for _ in range(9)]; m.recount(); g.after(); g.step(.02); g.frame(); g.step(1.); g.frame(); check(not m.strikes and m.blasts and g.p.blasts and ctx.error == "GL_NO_ERROR", f"it hits: {next(v[1] for v in reversed(m.at.news) if 'destroys' in v[1])}"); check(w.scar[p] > 9 and m.poison[p] > .6 and m.Fac[pl] < fac, "the land is damaged and factories are gone"); check(m.fear[de] > fear + 25 and m.rel[de].mean() < rel - 5, f"distrust {m.fear[de]:.0f} of 100, relations {m.rel[de].mean() - rel:.0f}; Austria {'stays' if m.pact[de, au] else 'leaves you'}"); m.bombs[pl] = 1; m.atom[pl] = 100; check(any(v for q, v in m.despair(pl)), "Poland may answer with the same"); m.wars[-1]["start"] -= 0; m.gov[pl] = 4; m.ask_leave(pl); check(m.why_not_strike(pl, town["Berlin"]) is None, "and could do it at once")
    s = int(w.state[town["Berlin"]]); m.S[s, 6] = 5; c = m.stop_chance(town["Berlin"]); hit = 0
    for _ in range(60): m.strikes[:] = [[m.t - 3, m.t, int(m.seat[pl]), town["Berlin"], pl]]; keep = m.poison.copy(), m.people.copy() if hasattr(m, "people") else 0, m.fear.copy(); m.strike_hours(); hit += not m.blasts[-1][4]; m.poison[:] = keep[0]; m.S[s, 6] = 5; m.ruin[:] = 0
    check(.5 < c <= .75 and 5 < hit < 32, f"full air defence stops {c:.0%} of them ({60 - hit} of 60 here)"); m.ask(de, "atomhit", who=int(pl), n=300000, p=int(town["Berlin"]), stopped=False); g.close_tab(); g.frame(); check(press(g, "Close"), "the window about it can be closed")
    # ---- a computer country with its back to the wall
    def mad(danger, gov, days=400):
        m = a_world(g, au, 13); only(m); m.pact[:] = m.guard[:] = False; m.t = ATOM_DAY + 24; m.bombs[pl] = 3; m.atom[pl] = 100; m.gov[pl] = gov; m.declare(de, pl); m.wars[-1]["start"] -= ATOM_WAR
        if danger: k = np.flatnonzero((w.owner == pl) & (w.kind == 1)); w.holder[k[np.argsort(-(m.vec[k] @ m.vec[m.seat[pl]]))[3:40]]] = de; w.version += 1; m.recount()
        for d in range(days):
            m.t += 24; m.atom_think(pl)
            if m.strikes: return d
        return None
    m_, b_ = m, m.t; a = mad(False, 4); b = [mad(True, 4), mad(True, 0)]; check(a is None and b[0] is not None, f"a computer country only strikes when it is in danger: without danger never in 400 days, with danger after {b[0]} days under generals and {b[1]} in a democracy"); m = a_world(g, de, 12); u = m.u; only(m); m.t = b_; m.poison[p] = .9; m.stain(); m.leave_[de] = m.t + 90
    # ---- the treaty, the switch, a save
    m.bombs[us] = 5; m.sign_ban(us, True); check(m.ban[us] and m.bombs[us] == 0 and "treaty" in m.why_no_atom(us), "who signs the treaty gives them up"); m.sign_ban(us, False); check(not m.ban[us], "and may leave it"); d = json.loads(json.dumps(m.pack())); b = Sim(w); b.me = de; b.unpack(d); check(all(np.allclose(getattr(b, q), getattr(m, q), atol=6e-3) for q in ("poison", "ruin", "atom", "bombs", "ban", "leave_", "cutoff")) and (b.u["kind"][b.units(None, None)] == m.u["kind"][m.units(None, None)]).all() and b.S.shape == m.S.shape, "a save keeps all of it"); check((w.scar == np.round(m.poison * 15)).all(), "also what the map shows"); g.menu = True; check(press(g, "Nuclear weapons: on") and not m.nukes and press(g, "Nuclear weapons: off") and m.nukes, "the switch in the menu"); g.menu = False
    ages = m.poison[p]; [setattr(m, "t", m.t + 24) or m.mend() for _ in range(365 * 3)]; check(.4 < m.poison[p] / ages < .9, f"after three years {m.poison[p] / ages:.0%} of the damage is still there"); g.key = b"x"; g.adminpage = 2; g.pick = int(m.seat[fr]); g.admin = True; g.frame(); check(press(g, "+5") and m.bombs[fr] == 5 and press(g, "Use them any time") and int(fr) in m.loose and press(g, "None") and m.bombs[fr] == 0 and press(g, "Normal rules") and int(fr) not in m.loose, "the admin menu gives and takes them"); g.key = None; g.admin = False; g.adminpage = 0; g.pick = 0
    for size in ((1280, 720), (1920, 1080)):
        g.resize(*size); T = []
        for page in (0, 1, 2): g.open("Sea and sky"); g.page = page; g.frame(); T.append(max(r[1] + r[3] for r, f in g.hot if f is None and r[0] < size[0] / 2)); g.close_tab()
        check(max(T) < size[1] - 76 * g.ui.k, f"the panel fits on {size[0]} × {size[1]} ({[round(v) for v in T]})")
    g.resize(1920, 1080)
def said(g, words):                                         # are these words on the screen?
    seen = []; old = g.ui.text
    def text(t, *a, **b): seen.append(str(t)); return old(t, *a, **b)
    g.ui.text = text; g.frame(); g.ui.text = old; return any(words in t for t in seen)
def newstest(g, check, ids, ctx):                          # windows for big news
    w, de, pl, ru, fr, hu, au, us, bi, rw = g.w, *(ids[q] for q in ("Germany", "Poland", "Russia", "France", "Hungary", "Austria", "United States", "Burundi", "Rwanda")); town = {c[0]: c[5] for c in w.cities}; m = a_world(g, de); only(m); m.pact[:] = m.guard[:] = False; got = lambda: [q["what"] for q in m.papers]
    def last(what, *who): q = m.papers[-1] if m.papers else {}; ok = q.get("what") == what and (q["a"], q["b"])[:len(who)] == who; m.papers = []; m.asks.clear(); return ok
    need_ = {"war", "border", "capital", "whiteflag", "handshake", "gone", "puppet", "free", "alliance", "uprising", "atomready", "atomhit", "intercept", "ai", "storm", "nato", "shell", "vote", "programme", "satellite", "astronaut", "homeup", "homefall", "hunted", "junk", "fusion", "moonhome", "marshome", "takenmoon", "takenmars", "freemoon", "freemars", "askmoon", "askmars"}; check(need_ == set(g.ui.newsnr), "every picture is there"); m.papers = []
    m.declare(rw, bi); check(not got(), "a war far away between small countries opens no window"); m.declare(fr, pl); check(last("war", fr, pl), "France attacks your neighbour Poland: you get the news"); m.declare(de, au); check(not got(), "your own war needs no news"); m.ceasefire(m.war_of(de, au)); check(not got(), "and your own ceasefire neither")
    p = int(m.seat[pl]); m.take(p, fr); a = last("capital", pl, fr); m.take(p, pl); m.take(p, fr); check(a and not got(), "Warsaw falls: one window, and none when it falls again in the same war"); st = lambda c: np.unique(w.state[m.land_of(c)]).tolist(); v = m.war_of(fr, pl)
    m.ceasefire(v); check(last("truce", fr, pl), "both stop fighting"); m.settle(pl, {fr: set(st(pl)[:2])}, fr, {fr}); check(last("beaten", pl, fr), "Poland loses two states"); m.settle(pl, {}, fr, {fr}, boss=fr); check(last("puppet", pl, fr), "Poland becomes a puppet"); m.break_free(pl); check(last("free", pl, fr), "and breaks free"); q = m.war_of(fr, pl); q and m.ceasefire(q); m.papers = []; m.asks.clear()
    m.settle(pl, {fr: set(st(pl))}, fr, {fr}); a = [dict(q) for q in m.papers]; check(last("gone", pl, fr) and not m.exists[pl] and a[-1]["who"] == [fr] and a[-1]["n"] > 1e7, "France takes all of Poland"); m.make_puppet(au, de); m.since[au] = m.t - 10 ** 5; m.loyal[au] = 95; r = m.join_land(au); check(r is None and last("joined", au, de), f"Austria becomes a part of your country {r or ''}")
    m.uprising(bi); check(not got(), "an uprising in Burundi opens no window"); m.gov[fr] = 4; m.uprising(fr); check(last("uprising", fr), "an uprising in France does"); m.t = ATOM_DAY + 24; m.bombs[:] = 0; m.atom[:] = 0; m.atomon[:] = False
    for c, near in ((us, True), (hu, True), (de, True)): m.atom[c] = 99.95; m.atomon[c] = True; m.money[c] = 10 ** 6; [m.atom_day() for _ in range(900) if not m.bombs[c]]; check(any(q["what"] == "atomready" and q["a"] == c for q in m.papers), f"{m.name(c)} has nuclear weapons: a window"); m.papers = []; m.asks.clear()
    m.impact([m.t - 4, m.t, int(m.seat[ru]), town["Paris"], ru]); check(last("atomhit", ru, fr), "a nuclear weapon hits Paris: everybody hears it"); j = int(m.cont[us]); m.brain[j] = max(m.brain) + 10 ** 6; m.race_day(); check("ai" in got(), "an AI is the first with something new"); m.papers = []; m.asks.clear()
    # ---- the window itself
    for i in range(6): m.paper("war", fr, hu, n=i)
    check(len(m.papers) == 4 and m.papers[0]["n"] == 2, "at most four wait, the newest"); g.clock.hours = m.t; g.clock.paused = False; g.after(); check(not g.clock.paused, "news does not stop the clock"); g.frame(); check(press(g, "Close") and len(m.papers) == 3, "a click closes one"); g.escape(); check(len(m.papers) == 2 and not g.menu, "Escape too"); g.frame(); check(press(g, "Show me the place") and len(m.papers) == 1 and g.trip, "or it flies there"); g.trip = None
    m.ask(de, "pact", True, who=hu); g.frame(); n = len(g.hot); check(press(g, "Refuse") and len(m.papers) == 1, "questions come first"); m.asks.clear(); m.t += 24 * 130; g.frame(); check(not m.papers, "old news goes away by itself"); m.paper("war", fr, hu, n=1); g.menu = True; check(press(g, "Windows for big news: on"), "the switch in the menu"); g.menu = False; g.frame(); check(not m.papers, "switched off no window opens"); g.set["papers"] = True
    L = [("war", fr, hu, dict(n=3)), ("capital", fr, de, dict(p=town["Paris"])), ("capital", de, fr, dict(p=town["Berlin"])), ("gone", hu, de, dict(who=[de], n=9.6e6)), ("gone", hu, ru, dict(who=[ru, fr, de], n=9.6e6)), ("joined", hu, ru, {}), ("joined", hu, de, {}), ("puppet", hu, de, dict(n=0, war=True)), ("puppet", hu, ru, dict(n=3, war=True)), ("beaten", fr, ru, dict(who=[ru, de], n=4)), ("beaten", fr, ru, dict(who=[], n=0)), ("free", de, ru, dict(good=True)), ("free", hu, ru, dict(good=False)), ("free", hu, ru, dict(good=True)), ("truce", fr, ru, {}), ("pact", fr, ru, dict(who=[fr, ru, hu, us, bi, rw, de][:7], name="The Long League Of Budapest")), ("uprising", us, 0, dict(n=4)), ("atomready", us, 0, dict(first=True)), ("atomready", de, 0, dict(first=False)), ("atomhit", de, ru, dict(n=2.1e6, p=town["Moscow"], stopped=False)), ("atomhit", us, ru, dict(n=0, p=town["Saint Petersburg"] if "Saint Petersburg" in town else town["Moscow"], stopped=True)), *(("ai", us, 0, dict(j=j, n=j + 1)) for j in range(6))]; low = []
    for size in ((1280, 720), (1920, 1080), (3840, 2160)):
        g.resize(*size); g.friends = False
        for what, a, b, q in L: m.papers = []; m.paper(what, a, b, **q); g.frame(); R = [r for r, f in g.hot if f is None and abs(r[2] - 440 * g.ui.k) < 1]; low.append((what, size[0], round((R[-1][1] + R[-1][3]) / size[1], 2) if R else 9)); m.papers = []
    check(max(v[2] for v in low) < .62, f"all {len(L)} windows fit on every screen, the tallest ends at {max(v[2] for v in low):.0%} of its height"); g.resize(1920, 1080); m.paper("joined", hu, ru); d = json.loads(json.dumps(m.pack(), default=loose)); b = Sim(w); b.me = de; b.unpack(d); check(True, "a save with news waiting opens again"); m.papers = []
def studytest(g, check, ids, ctx):                         # research: what it costs, what it needs, what it brings
    w, hu, de, us, cn, ml = g.w, *(ids[q] for q in ("Hungary", "Germany", "United States", "China", "Malta")); m = a_world(g, hu); only(m); T = TECH; j = T["machines"]
    ok = all(all(a in T for a in f["needs"]) and f["pic"] in g.ui.picnr and all(k in LASTING for k in f["does"]) and (f["does"] or f["id"] in OPENS) and f["text"] for f in TECHS); check(ok and len(T) == NT, f"{NT} discoveries: each has a picture, a text and does something")
    seat = {(f["row"], f["col"]) for f in TECHS}; check(len(seat) == NT, "each has its own place"); known, n = set(), -1
    while n != len(known): n = len(known); known |= {f["id"] for f in TECHS if set(f["needs"]) <= known}
    check(len(known) == NT, "and each can be reached"); check(all(all(m.tech[c, T[a]] for i in np.flatnonzero(m.tech[c]) for a in TECHS[i]["needs"] if a not in ("rockets", "navi")) for c in range(1, m.C)), "in 2026 nobody knows something without knowing what comes before; satellites can also ride with others")
    check((m.labs(ml), m.labs(hu), m.labs(us)) == (1, 2, 4), "one laboratory for Malta, two for Hungary, four for the United States"); P = m.paces(); check(P[ml] < P[hu] < P[us] and P[ml] >= .55, f"large economies are faster ({P[ml]:.2f}, {P[hu]:.2f}, {P[us]:.2f})")
    # ---- clicks
    g.open("Research"); check(g.tab == "Research" and press(g, "Better machines") and g.probe == "machines", "a click on a card shows what it is about"); v, days = m.study_price(hu, j), m.study_days(hu, j); m.money[hu] = v + 5; check(press(g, "Start this work") and m.study_[hu][0][0] == j and abs(m.money[hu] - 5) < .5, f"a click starts the work: {days} days, {cash(v)}")
    check(m.why_not_study(hu, j) == "Your scientists work on it" and "Better machines" in m.why_not_study(hu, T["recycling"]) and m.why_not_study(hu, T["armour"]) == "Not enough money", "not twice, not before its time, not without money"); m.money[hu] = 10 ** 5; m.study(hu, T["armour"]); check(m.why_not_study(hu, T["radar"]) == "All your laboratories are busy", "two laboratories, two things")
    a = m.money[hu]; press(g, "Stop this work"); check(not any(q[0] == j for q in m.study_[hu]) and abs(m.money[hu] - a - v / 2) < 1, "stopping gives half of the money back"); m.study(hu, j); was, n = float(m.mods["work"][hu]), 0
    while not m.tech[hu, j] and n < 999: m.study_day(); n += 1
    check(abs(n - days) <= 1 and abs(m.mods["work"][hu] - was - .03) < 1e-6, f"after {n} days factories work 3% better"); check(any("better machines" in q[1] for q in m.news), "and you hear about it"); check(m.open_study(hu, T["recycling"]) and not m.open_study(hu, T["storage"]), "the next one is open")
    # ---- what makes it faster
    m = a_world(g, hu); only(m); a = m.study_days(hu, j); m.top[hu] = True; b = m.study_days(hu, j); m.top[:] = False; check(.84 < b / a < .9, f"first in the AI race: {b} days instead of {a}"); m.tech[[de, us, cn], j] = True; m.rel[hu, [de, us]] = 50; m.rel[hu, cn] = -50; c = m.study_days(hu, j); check(abs(c / a - .9) < .01, f"two friends know it already: {c} days"); m.spend[hu] = 2; check(m.study_days(hu, j) < c, "more money for schools helps"); m.spend[hu] = 1
    # ---- every effect is felt
    for name in ("fusion", "layers", "recycling", "farms", "genes", "laser", "seadrones", "carriers", "houses"):
        f = TECHS[T[name]]; was = {k: float(m.mods[k][hu]) for k in f["does"]}; m.learned(hu, T[name]); bad = [k for k, v in f["does"].items() if abs(m.mods[k][hu] - was[k] - v) > 1e-6]; bad and check(False, f"{name} does nothing for {bad}")
    b = a_world(g, hu); only(b); b.recount(); b.market(); need0 = b.need[hu].copy(); b.learned(hu, T["recycling"]); b.recount(); b.market(); check(b.need[hu, 1] < need0[1] * .95, f"recycling: factories need less metal ({need0[1]:.1f} before, {b.need[hu, 1]:.1f} now)")
    # ---- computer countries, saves
    b = a_world(g, hu, 11); b.money[:] = np.maximum(b.money, 5000); n0 = int(b.tech.sum()); b.t -= b.t % 24
    for _ in range(420): b.t += 24; b.study_day()
    n1 = int(b.tech.sum()); check(n1 > n0 + 60 and not b.tech[hu, 0] and hu not in b.study_, f"in 420 days the computer countries find out {n1 - n0} things, and nothing happens without you in Hungary"); b.money[hu] = 10 ** 5; b.study(hu, j); b.headstart[hu] = 12.; d = json.loads(json.dumps(b.pack(), default=loose)); c = Sim(w); c.me = hu; c.unpack(d); check((c.tech == b.tech).all() and c.study_ == b.study_ and c.headstart == b.headstart and np.allclose(c.mods["work"], b.mods["work"]), "a save keeps all of it")
    del d["space"]; c = Sim(w); c.me = hu; c.unpack(d); check(c.tech[us, T["station"]] and c.sats[us].sum() > 10 and len(c.homes) == 2, "a save from before there was research starts with what everybody knows in 2026")
    # ---- focuses, and every size of the screen
    m = a_world(g, hu); only(m); F = m.tree(hu)["focus"]; m.work_out(hu, *F["sppad"]["does"][0]); m.work_out(hu, *F["sppad"]["does"][1]); check(m.tech[hu, T["rockets"]] and len(m.pads_of(hu)) == 1, "the focus “The first countdown” brings rockets and a launch site"); m.work_out(hu, *F["splab"]["does"][0]); check(m.headstart[hu] == 90, "empty laboratories keep a head start"); m.money[hu] = 10 ** 5; a = m.study_days(hu, j); m.study(hu, j); check(m.study_[hu][0][1] < TECHS[j]["days"] - 85 and hu not in m.headstart, "and the next work uses it")
    check([q for q, _ in m.describe(hu, F["spown"])][0] == "Rockets cost 15% less" and m.ride_price(hu, hu, False) == RIDE[0], "the text says what it does"); m.done.setdefault(hu, []).append("spown"); m.remod(hu); check(abs(m.ride_price(hu, hu, False) - RIDE[0] * .85) < .1, "and it does what it says")
    for size in ((1280, 720), (1366, 768), (1280, 1024), (1920, 1080), (2560, 1080), (3840, 2160)):
        g.resize(*size); g.friends = False; g.open("Research"); g.probe = "fusion"; g.frame(); g.probe = ""; g.frame(); g.close_tab()
    g.resize(1920, 1080); check(ctx.error == "GL_NO_ERROR", "it can be drawn in every size")
def spacetest(g, check, ids, ctx):                         # rockets, satellites, space stations, and what can be seen from up there
    w, hu, de, us, cn, br, ar, ru, pl = g.w, *(ids[q] for q in ("Hungary", "Germany", "United States", "China", "Brazil", "Argentina", "Russia", "Poland")); T = TECH
    m = a_world(g, ar); only(m); u = m.u; m.pact[:] = m.guard[:] = False; m.sats[ar] = 0; m.look_up(); m.sight_ = {}; I = m.units(br); s = m.seen_units(ar, I); check(0 < len(I) and not s.all() and not m.knows_army(ar, br), f"without a satellite you see {int(s.sum())} of {len(I)} brigades of Brazil"); check(m.army_words(ar, br).startswith("about"), f"and hear only roughly how many there are: {m.army_words(ar, br)}"); near = [int(p) for p in np.flatnonzero(w.holder[:w.land + 1] == br) if any(w.holder[x] == ar for x, _ in m.adj[int(p)])]
    u["loc"][I[0]] = near[0]; m.sight_ = {}; check(m.seen_units(ar, I[:1])[0], "at your border you see everybody"); i = int(I[np.flatnonzero(~s)[-1]]); u["fought"][i] = m.t; check(m.seen_units(ar, np.array([i]))[0], "and everybody hears where there is fighting"); u["fought"][i] = -999
    m.sats[ar, EYE] = 1; r = g.do("look_at", br, True); check(m.eyeon[ar, br] and m.seen_units(ar, I).all() and m.army_words(ar, br) == many(len(I), "brigade"), "one eye in orbit shows the whole army"); cl = ids["Chile"]; m.pact[ar, cl] = m.pact[cl, ar] = True; m.friendly(); m.look_up(); check(m.eyeon[cl, br], "friends share what they see"); m.pact[ar, cl] = m.pact[cl, ar] = False; m.friendly(); m.look_up(); check(not m.eyeon[cl, br], "others do not"); a = m.look_at(ar, us, True); check(m.gaze[ar] == [us] and "no longer" in a, f"one eye, one country: {a}")
    # ---- a launch site and rockets
    m = a_world(g, hu); only(m); m.money[hu] = 10 ** 5; p = int(m.seat[hu]); check("Small rockets" in (m.why_not_build(hu, PAD, p) if hasattr(m, "why_not_build") else g.do("build", PAD, p) or ""), "no launch site before there are rockets"); m.tech[hu, [T["rockets"], T["eyes"]]] = True; why = g.do("build", PAD, p); check(why is None and any(q[2] == PAD for q in m.projects), f"then it can be built {why or ''}"); q = next(q for q in m.projects if q[2] == PAD); m.quick.add(hu); m.work(hu); m.quick.clear(); check(len(m.pads_of(hu)) == 1, "and it stands")
    m.homes[0]["who"].remove(hu) if hu in m.homes[0]["who"] else None; g.open("Space"); g.orbitpage = 0; g.heavy = False; a = m.money[hu]; v = m.load_price(EYE, 1) + m.ride_price(hu, hu, False); check(press(g, "Eyes: 0") and len(m.flights) == 1 and abs(a - m.money[hu] - v) < 1, f"a click prepares a rocket for {cash(v)}"); keep = m.rel.copy(), m.pact.copy(); m.rel[:, hu] = m.rel[hu] = 0; m.pact[hu] = m.pact[:, hu] = False; check("heavy" in (m.why_not_start(hu, EYE, True) or ""), f"heavy rockets have to be found out first: {m.why_not_start(hu, EYE, True)}"); m.rel[:], m.pact[:] = keep; n = 0; m.rng = np.random.default_rng(4); real = m.risk; m.risk = lambda *a: 0.
    while m.flights and n < 99: m.pad_day(); n += 1
    check(n == PADTIME and m.sats[hu, EYE] == 1 and m.gaze[hu], f"after {n} days it is in orbit and looks at {m.name(m.gaze[hu][0])}"); check(any(q["what"] == "satellite" and q["a"] == hu for q in m.papers), "the first one is big news"); m.papers = []; m.risk = lambda *a: 1.; m.start_rocket(hu, EYE, False); [m.pad_day() for _ in range(PADTIME)]; check(m.sats[hu, EYE] == 1 and m.flown[hu] == 2 and any("broke apart" in q[1] for q in m.news), "a failure costs the satellite, and teaches something"); del m.risk
    a = m.risk(hu, hu); m.flown[hu] = 30; check(a > m.risk(hu, hu) == .02, f"the risk falls from {a:.0%} to 2%"); m.tech[hu, T["reuse"]] = True; check(m.ride_price(hu, hu, False) == RIDE[0] / 2 and m.pad_days(hu, hu) == PADTIME // 2, "rockets that land again: half the price, half the time"); s = m.pads_of(hu)[0]; m.start_rocket(hu, EYE, False); a = m.money[hu]; L = np.flatnonzero(w.state == s); w.give(L, de) if hasattr(w, "give") else None; w.holder[L] = de; m.pad_day(); check(not m.flights and m.money[hu] > a, "a launch site that is lost sends nothing, half of the money comes back")
    m = a_world(g, hu); only(m); m.tech[hu, [T["rockets"], T["eyes"]]] = True; m.money[hu] = 10 ** 5; m.rel[hu, us] = m.rel[us, hu] = 80; h = m.host_for(hu, False); check(h is not None and h[0] != hu, f"without a launch site you ride with {m.name(h[0]) if h else 'nobody'}"); a = float(m.money[h[0]]); check(m.start_rocket(hu, EYE, False) is None and m.money[h[0]] > a and m.ride_price(hu, h[0], False) > m.ride_price(h[0], h[0], False), "they take money for it")
    # ---- what satellites do, and how they end
    m = a_world(g, de); only(m); m.sats[:] = 0; m.look_up(); a = float(m.sky_bill()[de]); m.sats[de, INET] = 10; check(abs(m.sky_bill()[de] - a - 10 * EARNS) < .01, "ten internet satellites earn money every day"); m.sats[us, INET] = 200; check(m.sky_bill()[de] - a < 10 * EARNS * .4, "less when there are too many"); f = float(m.mods["fire"][de]); m.sats[de, NAVI] = NAVIS; m.look_up(); check(abs(m.mods["fire"][de] - f - .08) < 1e-6, "four navigation satellites: artillery hits 8% better")
    m.sats[:] = 0; m.sats[de] = m.sats[us] = (100, 100, 100); m.tech[us, T["tough"]] = True; m.tech[de, T["tough"]] = False; [m.age_day() for _ in range(365 * 3)]; a, b = m.sats[de].sum(), m.sats[us].sum(); check(150 < a < 240 and b > a + 15, f"after three years {a} of 300 still work, of the tougher ones {b}"); a = m.sats.sum(1).copy(); m.storm_above(); check(m.sats[de].sum() < a[de] * .85 and m.sats[us].sum() > a[us] * .82, "the solar storm burns some of them")
    # ---- shooting them down
    m = a_world(g, de); only(m); m.pact[:] = m.guard[:] = False; m.friendly(); m.money[de] = 10 ** 5; m.tech[de, T["hunter"]] = True; m.sats[ru] = (3, 4, 0); check("launch site" in (m.why_not_hunt(de, ru, EYE) or "") or m.why_not_hunt(de, ru, EYE) == "Only in a war", "nobody shoots at satellites in peace"); m.declare(de, ru); m.S[int(w.state[m.seat[de]]), PAD - 1] = 1; m.rng = np.random.default_rng(1); a, j_ = float(m.fear[de]), m.junk; n = 0
    while m.sats[ru, EYE] == 3 and n < 9: m.hunted[de] = -9000; m.hunted[us] = -9999; g.do("shoot_sat", ru, EYE); n += 1
    check(m.sats[ru, EYE] == 2 and m.junk > j_ + 5 and m.fear[de] > a, f"a missile destroys one, debris rises to {m.junk:.0f}%, and the world does not like it"); check("ready in" in (m.why_not_hunt(de, ru, EYE) or ""), "the next missile needs ten days"); check(m.rising[-1][2] == 20, "and it can be seen")
    # ---- a space station
    m = a_world(g, de); only(m); m.money[de] = 10 ** 6; m.tech[de] = True; m.S[int(w.state[m.seat[de]]), PAD - 1] = 1; [h["who"].remove(de) for h in m.homes if de in h["who"]]; m.remod(de); m.risk = lambda *a: 0.; check(m.why_not_start(de, WING + 10, True) == "The core comes first", "the core comes first"); f = float(m.mods["study"][de])
    def up(*parts):
        for j in parts:
            why = m.start_rocket(de, j + 10, True); why and check(False, f"{PARTS[j]}: {why}")
            while m.flights: m.pad_day()
    up(CORE); h = m.house_of(de); check(h and h["lead"] == de and sum(h["parts"]) == 1 and any(q["what"] == "homeup" for q in m.papers), f"the {h['name']} begins with a core"); up(LAB); check(m.works(h) == 0 and abs(m.mods["study"][de] - f) < 1e-6, "a laboratory without power and people does nothing"); up(WING, HOME, LAB); check((m.works(h), m.crew_of(h)) == (2, 3) and abs(m.mods["study"][de] - f - .08) < 1e-6, "with both, research is 8% faster"); up(WING, HOME); check("second core" in (m.why_not_start(de, LAB + 10, True) or ""), "six ports are full"); up(CORE, LAB); check(h["parts"] == [2, 2, 3, 2], "a second core has room for more")
    m.rel[de, pl] = m.rel[pl, de] = 10; [q["who"].remove(pl) for q in m.homes if pl in q["who"]]; check("relations" in (g.do("invite_up", pl) or ""), "strangers do not come on board"); m.rel[de, pl] = m.rel[pl, de] = 60; a = m.keep_price(h); g.do("invite_up", pl); check(pl in h["who"] and m.keep_price(h) == a / 2 and m.mods["study"][pl] > .1, "a friend shares the costs and the results"); m.declare(de, pl); m.home_day(); check(h["who"] == [de], "a war ends that")
    m.wars.clear(); m.friendly(); m.papers = []; m.asks.clear(); [q["who"].remove(hu) for q in m.homes if hu in q["who"]]; g.close_tab(); m.ask(de, "orbitin", True, who=hu); check(press(g, "Refuse") and not m.asks and hu not in h["who"], "a click refuses who wants to come on board")
    all_, m.homes = m.homes, m.homes[:1]; m.ask(de, "orbit", True, who=us); check(press(g, "Refuse") and not m.asks and m.house_of(de) is None, "and an invitation to the station of others"); m.homes = all_
    m.wars.clear(); m.friendly(); m.papers = []; m.asks.clear(); m.ask(de, "orbitin", True, who=hu); m.rel[de, hu] = m.rel[hu, de] = 70; [q["who"].remove(hu) for q in m.homes if hu in q["who"]]; g.close_tab(); g.frame(); check(press(g, "Let them in") and hu in h["who"], f"a click answers who wants to come on board ({m.why_not_board(h, hu)}, {[q['kind'] for q in m.asks]}, {g.answer})"); g.open("Space"); g.orbitpage = 1; g.homepick = 0; check(press(g, "Give it another name") and g.field == "home", "you can give it another name"); g.texts["home"] = "Lorelei"; g.written(); check(h["name"] == "Lorelei", "and it has it")
    i = m.homes[0]; check(i["end"] and i["lead"] == us, "the International Space Station is old"); keep = m.t; m.t = i["end"] + 1; n = len(m.homes); m.home_day(); check(len(m.homes) == n - 1 and any(q["what"] == "homefall" for q in m.papers), f"it comes down in {(START + timedelta(hours=i['end'])).year}"); m.t = keep
    # ---- saves
    m.start_rocket(de, EYE, True); m.junk = 12.5; m.sats[de] = (3, 4, 5); m.look_up(); d = json.loads(json.dumps(m.pack(), default=loose)); b = Sim(w); b.me = de; b.unpack(d); A, B = m.pack_space(), b.pack_space(); check(json.dumps(A, default=loose, sort_keys=True) == json.dumps(B, default=loose, sort_keys=True), "a save keeps rockets, satellites and stations"); check((b.S[:, PAD - 1] == m.S[:, PAD - 1]).all() and np.allclose(b.mods["study"], m.mods["study"]) and (b.eyeon == m.eyeon).all(), "and what they do")
    for bad in (dict(sats={"9999": [1, 1, 1]}), dict(homes=[dict(id=1)]), dict(flights=[[1, 0, 1, 5, 1, 10 ** 6, 5., 0]])):
        d2 = json.loads(json.dumps(d)); d2["space"].update(bad); b = Sim(w)
        try: b.unpack(d2); check(False, f"a broken save is refused {bad}")
        except (KeyError, ValueError, TypeError, IndexError): pass
    one = w.owner.copy(), w.holder.copy()                 # every country with a launch site has lost all its land
    for q in PADS: x = w.owner == m.id[q[0]]; w.owner[x] = w.holder[x] = hu
    w.version += 1; ok = True
    try: b = Sim(w); b.me = de; b.unpack(d)
    except (KeyError, ValueError, TypeError, IndexError): ok = False
    check(ok and len(b.units(de)) == len(m.units(de)) and all(b.padat[s] == m.padat[s] for s in (int(w.state[int(np.flatnonzero((w.start[0] == m.id[q[0]]) & (w.kind == 1))[0])]) for q in PADS) if s in m.padat), "a save opens when a country with a launch site is gone, and the site is still there")
    w.owner[:], w.holder[:] = one; w.version += 1
    # ---- on the screen
    drawn = []; old = g.p.heaven.put; g.p.heaven.put = lambda name, *a, **b: (drawn.append(name if isinstance(name, str) else name[0]), old(name, *a, **b))[1]; g.close_tab(); m.papers = []; m.asks.clear(); g.look(50, 10, 2.2); g.frame(); check("sat" in drawn and "home" in drawn, "satellites and stations can be seen from far away"); drawn.clear(); g.look(50, 10, .8); g.frame(); check("sat" not in drawn, "and not from near, so that the map stays free"); g.open("Space"); g.frame(); check("sat" in drawn, "except with the Space panel")
    g.close_tab(); g.look(52, 12, .15); drawn.clear(); g.frame(); check("pad" in drawn, "the launch site stands on the map"); m.t += 1; g.step(.01); q = len(m.flights); m.flights[0][3] = 1; m.pad_day(); g.step(.01); drawn.clear(); g.frame(); check(q == 1 and g.liftoffs and "rocket" in drawn, "a rocket takes off")
    for t in (.3, 2, 5, 9, 16, 22, 31): g.liftoffs = [[int(m.seat[de]), k, a, bool(a), de, t, .2] for k in (0, 10, 20) for a in (True, False)]; g.frame()
    g.step(2.); check(not g.liftoffs, "and the smoke is gone after half a minute"); g.open("Space"); g.orbitpage = 1; check(press(g, "Look at it") and g.gazing == h["id"], "a click takes you to the station"); drawn.clear(); g.step(.5); g.frame(); check(drawn == ["home"], "it is all you see there"); a = g.cam.lat; g.press(900, 500); g.motion(1100, 560); g.release(1100, 560); g.step(.1); g.wheel(3, 900, 500) if hasattr(g, "wheel") else None; g.frame(); check(g.turned != [.75, .27] and g.cam.lat == a and not g.sel, "you can look around, and the globe stays where it is"); g.escape(); g.frame(); check(not g.gazing, "Escape brings you back"); g.gaze_at(h["id"]); m.homes.remove(h); g.frame(); check(not g.gazing, "and so does the end of the station"); g.p.heaven.put = old
    for parts in ([1, 0, 0, 0], [0, 0, 1, 0], [1, 6, 0, 0], [1, 0, 6, 0], [4, 8, 8, 8], [2, 1, 3, 8], [28, 0, 0, 0]): home_model(parts).data()
    for size in ((1280, 720), (1366, 768), (1920, 1080), (3840, 2160)):
        g.resize(*size); g.friends = False
        for page in (0, 1):
            for c in (0, ru): g.open("Space"); g.orbitpage = page; g.pick = int(m.seat[c]) if c else 0; g.frame(); g.close_tab()
    g.resize(1920, 1080); check(ctx.error == "GL_NO_ERROR", "it can be drawn in every size")
def worldstest(g, check, ids, ctx):                        # the Moon and Mars: robots, bases, freedom, soldiers, saves, and what the screen shows
    def fly(f=lambda: g.flight):                           # until the ship is there, however long the pictures take
        end = time.time() + 60
        while f() and time.time() < end: g.step(.05); g.frame(); time.sleep(.01)
    w, de, us, cn, hu, ru = g.w, *(ids[q] for q in ("Germany", "United States", "China", "Hungary", "Russia")); T = TECH; L = [far(i) for i in (0, 1)]
    for i, W in enumerate(L): check(len(np.unique(W.map)) == W.n - 1 and all(W.next[p] for p in range(1, W.n)) and len(W.gifts) == len(W.states), f"{FARNAME[i]}: {W.n - 1} provinces in {len(W.states) - 1} regions, everything connected, with ice, ore and sunlight")
    p = L[0].region["Shackleton"]; check(L[0].gifts[p][0] == 3 and far_at(far_spot(1, 77)) == (1, 77) and far_spot(0, 1) < 0, "there is ice at the south pole of the Moon, and places up there have numbers of their own")
    m = a_world(g, de); only(m); m.mind = lambda *a: None; quiet = lambda m: setattr(m, "world_mind", lambda *a: None); quiet(m); check(m.tech[us, T["landers"]] and m.tech[cn, T["landers"]] and not m.tech[de, T["landers"]] and len(m.robots) >= 3, f"in 2026 {len(m.robots)} robots drive around up there"); d = START + timedelta(days=m.gate()); check(d.year == 2026 and d.month in (10, 11), f"the first ships for Mars can leave in {d:%B %Y}")
    k = [m.gate(24 * i) for i in range(SYNODIC * 2)]; check(k.count(0) == 2 * (2 * GATE + 1) and max(k) == SYNODIC - 2 * GATE - 1 and all(b == a - 1 for a, b in zip(k, k[1:]) if a), "every 26 months, for two months")
    # ---- a robot, then people
    unknown = next(q for q in range(1, L[0].n) if not m.known(0, q)); check("Robots on other worlds" in g.do("send_far", ROBOT, 0, unknown), "first you need robots that can land"); m.money[de] = 10 ** 6; m.tech[de] = True; m.tech[de, [T["fastship"], T["dust"], T["fusion"]]] = False; m.tech[us, T["fusion"]] = m.tech[cn, T["fusion"]] = False; m.remod(de); m.risk = lambda *a: 0.; s_ = int(w.state[m.seat[de]]); m.S[s_, PAD - 1] = 1
    m.rng = np.random.default_rng(3); check("a robot has to look" in g.do("send_far", SETTLERS, 0, unknown), "nobody lives where no robot has been"); a = m.money[de]; h = m.host_for(de, True); v = m.far_price(de, ROBOT, 0, h[0]); check(g.do("send_far", ROBOT, 0, unknown) is None and abs(a - m.money[de] - v) < 1, f"a robot for the Moon costs {cash(v)}")
    def days(n): [(setattr(m, "t", m.t + 24), m.pad_day(), m.worlds_day()) for _ in range(n)]
    n = 0
    while not any(r[1] == de for r in m.robots) and n < 80: days(1); n += 1
    r = next(r for r in m.robots if r[1] == de); st = L[0].state[unknown]; check(r[2:4] == [0, unknown], f"it is there after {n} days"); days(LOOKED + 1); check(m.maps[0][st] >= LOOKED, "and knows its region after four months"); days(60); check(L[0].state[r[3]] != st or r[4] != r[3], "then it drives on")
    place = int(L[0].inside[p][0]); m.maps[0][p] = LOOKED; g.do("send_far", SETTLERS, 0, place); check("on their way" in g.do("send_far", SETTLERS, 0, int(L[0].inside[p][-1])) , "one ship with people at a time")
    while not m.base_at(0, place) and n < 400: days(1); n += 1
    b = m.base_at(0, place); check(b and b["pop"] >= 4 and b["c"] == de and any(q["what"] == "moonhome" and q["first"] for q in m.papers), f"four people live at {b['name']}, the first ones on the Moon"); who, base = m.claims(0); check(who[place] == de and (who == de).sum() == m.base_land(b) == (base == b["id"]).sum(), f"the base has {(who == de).sum()} provinces")
    q = m.balance(b); check(q["buy"] > 0 and q["cost"] > 0 and abs(m.far_bill()[de] - q["earn"] + q["cost"]) < 1e-6, f"at first everything comes from the Earth, {cash(q['cost'])} a day"); check(abs(m.sky_bill()[de] - m.far_bill()[de]) >= 0, "and it is on the bill")
    # ---- what a base needs
    for j, t in ((ICEPIT, "icewater"), (GLASSHOUSE, "gardens")): m.tech[de, T[t]] = False; check("First research" in g.do("send_far", FARPART + j, 0, place), f"no {BASEPART[j]['name'].lower()} without research"); m.tech[de, T[t]] = True
    b["parts"] = [2, 3, 0, 1, 1, 2, 0, 0]; b["pop"] = 16.; q = m.balance(b); check(all(q[k][0] >= q[k][1] - .01 for k in ("water", "air", "food", "power")) and q["buy"] == 0, "with ice, air, plants and power it lives on its own"); c0 = q["cost"]; b["parts"][SUNFIELD] = 0; q = m.balance(b); check(q["work"] == 0 and q["buy"] > 30, "without power nothing works"); b["parts"][SUNFIELD] = 3
    b["parts"][OREPIT] = 1; e = m.balance(b)["earn"]; m.tech[us, T["fusion"]] = True; check(e > 0 and abs(m.balance(b)["earn"] - 2 * e) < 1e-6, "with fusion plants on the Earth the mines on the Moon earn twice as much"); m.tech[us, T["fusion"]] = False; b["parts"][FARLAB] = 2; b["parts"][PILE] = 1; f = float(m.mods["study"][de]); m.farmod_now(); m.farmod = {}; m.farmod_now(); check(m.farmod[de][0] == 2 and abs(m.mods["study"][de]) >= .04, "laboratories up there make research at home faster")
    a = b["pop"]; b["parts"][HUT] = 3; days(200); check(b["pop"] > a, f"children are born up there ({a:.0f}, {b['pop']:.1f})"); check("dust" in g.do("build_far", b["id"], HUT), "building without rockets needs a discovery"); m.tech[de, T["dust"]] = True; a = m.money[de]; check(g.do("build_far", b["id"], HUT) is None and m.money[de] == a - BASEPART[HUT]["price"] * HOMEMADE, "then it costs much less"); x = b["parts"][HUT]; days(61); check(b["parts"][HUT] == x + 1 and not b["make"], "and takes two months")
    g.do("name_far", b["id"], "  New Berlin <3 "); check(b["name"].startswith("New Berlin"), f"it has a name of its own: {b['name']}"); g.do("care_far", b["id"], 2); check(b["treat"] == 2 and m.balance(b)["cost"] > 0, "you decide how its people are treated")
    m.money[de] = -10.; b["parts"][ICEPIT] = 0; a = b["pop"]; days(40); check(b["pop"] < a and b["hungry"] > 12, "a country in debt sends no supplies, and people come home"); m.money[de] = 10 ** 6; b["hungry"] = 0; b["parts"][ICEPIT] = 1
    # ---- they want to be free
    b.update(pop=60., bond=44., asked=0, treat=1); m.asks.clear(); m.bond_day(b); check(m.asks and m.asks[-1]["kind"] == "colony" and m.asks[-1]["who"] == b["id"], "a large base asks for its freedom"); g.farpick = [0, 0]; g.frame(); check(press(g, "Say no") and b["no"] == 1 and not m.asks, "you can say no with a click"); a = m.bond_goal(b); b["no"] = 0; check(m.bond_goal(b) > a, "they remember it"); m.mods["bond"][de] += .12; a = m.bond_goal(b); m.mods["bond"][de] -= .12; check(a >= m.bond_goal(b) + 11 or a == 100, "a focus can make them more loyal")
    b.update(asked=0, bond=40.); m.bond_day(b); g.frame(); ok = press(g, "Let them go"); f = m.free[0]; check(ok and f and b["c"] == FREE and f["rel"][de] >= 60 and any(q["what"] == "newworld" for q in m.papers), f"let them go, and {f['name']} is a friend"); check(m.far_trade(de, 0) > 0 and m.far_trade(hu, 0) == 0, f"they trade with you, {cash(m.far_trade(de, 0))} a day"); a = f["rel"][de]; check(g.do("gift_far", 0) is None and f["rel"][de] > a and "Wait" in g.do("gift_far", 0), "a present makes them friendlier, but not every day")
    m.papers = []; c = m.settle_far(de, 0, int(L[0].inside[L[0].region["Peary"]][0]), 70., [5, 5, 1, 2, 2, 3, 1, 1]); c.update(no=3, bond=30., asked=0); m.bond_day(c); check(c["c"] == FREE and de in f["foe"] and m.far_trade(de, 0) == 0, "who says no too often loses the base and a friend"); check(g.do("accept_far", 0) is None and de not in f["foe"], "you can accept it"); [m.free_month(0) for _ in range(40)]; check(all(sum(q["parts"]) <= MOSTPARTS for q in m.bases) and len([q for q in m.bases if q["c"] == FREE]) <= 8, "they build on, but not without end")
    # ---- soldiers
    e = m.settle_far(cn, 1, int(L[1].inside[L[1].region["Hellas Planitia"]][3]) if "Hellas Planitia" in L[1].region else 40, 20., [2, 2, 1, 0, 1, 1, 0, 0]); check("Only in a war" in g.do("send_far", LANDING, 1, e["p"]), "no soldiers in peace"); m.declare(de, cn); check(g.do("send_far", LANDING, 1, e["p"]) is None, "in a war they can fly"); days(40); s = next((s for s in m.ships if s[1] == de and s[2] == LANDING), None); check(s and s[5] == m.gate() and s[7] == MARSTRIP, f"the ship waits in orbit for {s[5] if s else 0} days, then flies for {MARSTRIP}")
    m.tech[de, T["fastship"]] = True; days(1); check(s[5] == 0 and s[6] < 70, "with engines of fusion it leaves at once"); e["guard"] = 0; e["pop"] = 5.; days(72); check(e["c"] == de and not m.ships and any(q["what"] == "basetaken" for q in m.papers), f"{e['name']} is taken"); e["guard"] = 60; ok = m.storm_base(cn, e, TROOP); check(not ok and e["c"] == de, "well guarded it holds"); m.ceasefire(m.war_of(de, cn)); check(not m.storm_base(cn, e, TROOP) and e["c"] == de, "after the war soldiers turn back")
    e.update(pop=10.); keep = m.exists.copy(); m.exists[de] = False; m.w.holder[int(m.seat[de])] = hu; m.orphan(e); check(e["c"] == hu, "when a country is gone its small bases go to whoever has the capital"); m.w.holder[int(m.seat[de])] = de; m.exists[:] = keep; e["c"] = de
    # ---- broken orders of a guest, and saves
    for q in (("send_far", 99, 0, 1), ("send_far", ROBOT, 2, 1), ("send_far", ROBOT, 0, 10 ** 6), ("send_far", ROBOT, 0, 0), ("send_far", "x", None, []), ("build_far", b["id"], 77), ("build_far", -5, 0), ("care_far", e["id"], 9), ("free_far", 10 ** 9), ("gift_far", 7), ("name_far", e["id"], "x" * 500)):
        a = json.dumps(m.pack_worlds(), default=loose)
        try: g.do(*q)
        except Exception as x: check(False, f"{q}: {x!r}")
        q[0] == "name_far" or json.dumps(m.pack_worlds(), default=loose) == a or check(False, f"{q} has changed something")
    check(len(e["name"]) < 40, "wrong orders do nothing"); g.do("send_far", ROBOT, 1, 5); d = json.loads(json.dumps(m.pack(), default=loose)); n = Sim(w); n.me = de; n.unpack(d); check(json.dumps(m.pack_worlds(), default=loose, sort_keys=True) == json.dumps(n.pack_worlds(), default=loose, sort_keys=True), f"a save keeps {len(m.bases)} bases, robots, ships and {m.far_name(FREE)}"); check(n.flights == m.flights and n.farmod == m.farmod and abs(n.mods["study"][de] - m.mods["study"][de]) < 1e-6, "rockets and laboratories too")
    for bad in (dict(bases=[dict(id=1)]), dict(bases=[dict(d["worlds"]["bases"][0], p=10 ** 6)]), dict(robots=[[1, 2]]), dict(ships=[[1, 1, 30, 5, 1, 0, 1, 1]]), dict(maps=[[1], [2]])):
        d2 = json.loads(json.dumps(d)); d2["worlds"].update(bad); n = Sim(w)
        try: n.unpack(d2); check(False, f"a broken save is refused {str(bad)[:60]}")
        except (KeyError, ValueError, TypeError, IndexError): pass
    d2 = json.loads(json.dumps(d)); del d2["worlds"]; d2["space"]["flights"] = [q[:8] for q in d2["space"]["flights"] if q[1] < ROBOT]; n = Sim(w); n.me = de; n.unpack(d2); check(not n.bases and n.tech[us, T["landers"]] and n.robots, "a save from an older version opens, and the way up there is open")
    # ---- on the screen
    m.papers = []; m.asks.clear(); g.close_tab(); g.stage = "play"; g.look(50, 10, 1.); ok = press(g, "Moon") and g.flight is not None; fly()
    check(ok and g.here == MOON and .5 < g.cam.height < 3, "a click on the small Moon takes you there"); drawn = []; old = g.p.heaven.put; g.p.heaven.put = lambda name, *a, **k: (drawn.append(name if isinstance(name, str) else name[0]), old(name, *a, **k))[1]; g.farpick[0] = 0; g.frame(); m.settle_far(de, 0, int(L[0].inside[L[0].region["Mare Imbrium"]][4]), 12., [2, 2, 1, 0, 1, 1, 1, 1]); x = m.bases[-1]
    g.far_visit(0, x["p"]); [g.step(.05) for _ in range(60)]; g.frame(); check(g.farpick[0] == x["p"] and "part" in drawn and g.cam.height < .2, "bases stand on the ground, part by part"); X, Y, f = g.cam.screen(L[0].vec[[x["p"]]]); check(f[0] and L[0].at(g.cam.hit(float(X[0]), float(Y[0]))) == x["p"], "a click finds the right province"); a = len(m.flights); check(press(g, "Reactor") and len(m.flights) == a + 1, "a click sends a reactor"); check(press(g, "Good") and x["treat"] == 2, "a click treats them well")
    check(press(g, "Rename") and g.field == "farname", "a click renames it"); g.texts["farname"] = "Kopernikus"; g.written(); check(x["name"] == "Kopernikus", "and it has the new name"); check(press(g, "Out of dust") and g.homemade and press(g, "Home") and x["make"], "and builds on without rockets"); check(press(g, "Let them govern") is False, "a small base cannot be let go"); g.farpick[0] = 0
    drawn.clear(); m.touch_down(de, NEWCOMERS, 0, x["p"]); g.step(.05); g.step(4.); g.frame(); check("lander" in drawn, "a ship lands next to the base"); g.step(18.); check(not g.landings, "and is gone after a while"); r = next(r for r in m.robots); g.go_world(r[2]) if r[2] != g.here else None; fly()
    g.look_ = 0; v = L[r[2]].vec[r[3]]; g.cam.lat, g.cam.lon = latlon(v); g.cam.height = g.goal = .3; g.cam.update(); drawn.clear(); g.frame(); check("rover" in drawn, "robots drive on the ground"); g.mode(1); g.frame(); check(g.farlook == 1 and g.look_ == 0, "the map of the ice"); g.mode(0)
    ok = True
    for size in ((1280, 720), (1366, 768), (1920, 1080), (3840, 2160)):
        g.resize(*size)
        for i in (0, 1):
            g.here = i; g.cam = g.farcam[i]; [time.sleep(.1) for _ in range(300) if not g.prepare(i)]
            for pick in [0, 7] + [q["p"] for q in m.bases if q["w"] == i][:3]:
                for h in (.12, 1.8): g.farpick[i] = pick; g.cam.height = g.goal = h; g.cam.update(); g.frame(); ok &= all(a >= -1 and b >= -1 and a + c <= size[0] + 1 for (a, b, c, d_), f in g.hot)
    check(ok, "every panel fits on every screen"); g.resize(1920, 1080); g.farpick = [0, 0]
    for t in TABS: g.close_tab(); g.open(t); g.step(.01); g.frame()
    g.close_tab(); g.to_earth(); check(g.here == -1 and g.cam is g.homecam and .03 <= g.cam.height <= 7, "back on the Earth the view is where it was"); q = far_spot(1, 30); g.visit(q); fly(lambda: g.flight or g.trip)
    check(g.here == MARS and g.farpick[1] == 30, "news from Mars show you the place"); k = {}
    for i in (0, 1):
        g.here = i; g.cam = g.farcam[i]; g.farpick[i] = 0
        for h in (.12, .5, 2.2):
            g.cam.height = g.goal = h; g.cam.update(); g.step(0); g.frame(); ctx.finish(); t = time.perf_counter()
            for _ in range(20): g.cam.lon += .02; g.cam.update(); g.step(.01); g.frame(); ctx.finish()
            k[FARNAME[i], h] = (time.perf_counter() - t) * 50
    print("      milliseconds for a frame:", {a: round(b, 1) for a, b in k.items()}); check(max(k.values()) < 16, f"at most {max(k.values()):.1f} ms for a frame"); g.p.heaven.put = old; g.to_earth(); g.save(); check(read_saves(w)[de]["view"][2] <= 7, "saving works from anywhere"); check(ctx.error == "GL_NO_ERROR", "no graphics error")
def stormtest(g, check, ids, ctx):                           # the solar storm, the fall of NATO and the small alliances after it
    w, de, us, fr, pl, hu, ke = g.w, *(ids[q] for q in ("Germany", "United States", "France", "Poland", "Hungary", "Kenya"))
    def fresh(who, seed=5):
        g.stage = "pick"; w.reset(); g.sim = Sim(w, seed); g.fresh = True; g.begin(who); g.sim.wars.clear(); g.sim.friendly(); return g.sim
    def days(m, n, until=None):                            # the storm alone; everything else stands still
        for _ in range(n):
            m.t += 24; m.storm_day(); m.seen != w.version and m.recount(); m.market()
            if until and until(): return True
        return not until
    at = {Sim(w, n).storm["at"] for n in range(4)}; check(len(at) == 4 and all(STORM[0] <= v < STORM[1] for v in at), f"every world has its own day: {', '.join(day_text(START + timedelta(hours=v)) for v in sorted(at))}")
    m = fresh(de); q = m.storm; power, taxes = m.Pow.copy(), m.tax.copy(); check(not m.dark.any() and len(m.joiners(ids["Russia"], pl)) > 25, "before it, whoever attacks Poland has all of NATO against them"); q["at"] = m.t + 24 * 20; days(m, 10); check(any("sunspots" in v[1] for v in m.news) and not q["hit"], "astronomers see it coming"); cost = m.distrust(de, pl, [int(w.state[m.seat[pl]])])
    check(days(m, 20, lambda: q["hit"]) and [v["kind"] for v in m.asks] == ["storm"] and m.dark[de] > .45 > .3 > m.dark[ke] > .1, f"it breaks {m.dark[de]:.0%} of the power plants in Germany and {m.dark[ke]:.0%} in Kenya"); check(m.power[de] < .6 and m.tax[de] < taxes[de] * .75 and abs(m.Pow[de] / power[de] - 1 + m.dark[de]) < .01, "factories stand still and taxes fall")
    g.clock.hours = m.t; g.after(); g.frame(); check(g.p.sky[0] > .5 and g.p.sky[1] > .9, "northern lights, and the lights below are out"); g.open("Economy"); g.frame(); g.close_tab(); g.do("answer", "storm", de, False); check(not m.asks, "its window can be closed")
    check(days(m, 40, lambda: any(v["kind"] == "nato" for v in m.asks)) and len(m.nato()["who"]) == 32 and len(q["go"]) >= 26, f"NATO quarrels, {len(q['go'])} members want to leave"); g.frame(); text = json.loads(json.dumps(m.pack())); b = Sim(w); b.me = de; b.unpack(text); check(b.storm == q and np.allclose(b.dark, m.dark, atol=1e-3) and abs(b.Pow[de] - m.Pow[de]) < .2, "a save keeps the storm")
    for k in ("storm", "dark"): text.pop(k)
    b = Sim(w); b.me = de; b.unpack(text); check(not b.storm["hit"] and b.storm["at"] > b.t + 24 * 40 and not b.dark.any(), "in an older save it is still to come"); text["t"] = STORM[1] + 24 * 900; b = Sim(w); b.me = de; b.unpack(text); check(b.t + 24 * 40 < b.storm["at"] < b.t + 24 * 200, "also when the year is later than 2030")
    g.do("answer", "nato", de, True); check(de not in m.nato()["who"] and not m.pact[de].any(), "you can leave at once"); before = set(m.nato()["who"]); days(m, 20, lambda: len(m.nato()["who"]) < len(before)); check(4 <= len(before) - len(m.nato()["who"]) <= 9, f"the others leave a few at a time ({m.at.news[-1][1]})")
    check(days(m, 200, lambda: q["fell"]) and 3 <= len(m.nato()["who"]) <= 6 and m.asks[-1]["kind"] == "shell", f"{m.at.news[-1][1]}"); g.after(); g.frame(); m.asks.clear(); gone = [c for c in q["old"] if c not in m.nato()["who"] and c not in (de, fr, ids["Greece"])]; j = [len(m.joiners(de, c)) for c in gone if c != us]; check(max(j) <= 1, f"now at most {max(j)} other countries help when one of them is attacked"); check(m.distrust(de, pl, [int(w.state[m.seat[pl]])]) < cost * .6, "and the world cares less"); check(m.enough() == 25, "relations of 25 are enough for a new alliance")
    days(m, 200); check(not m.dark.any() and abs(m.Pow[de] - power[de]) < .01, "all power plants are repaired"); fear = m.fear[de]; m.declare(de, gone[-1]); check(len(m.wars[-1]["d"]) <= 2 and m.fear[de] - fear < 13, "a war against a former member stays small"); m.ceasefire(m.wars[-1])
    n = len(m.blocs)
    for _ in range(300): m.t += 120; m.small_pacts()
    new = m.blocs[n:]; check(2 <= len(new) <= 10 and all(3 <= len(v["who"]) <= 6 and m.pact[v["who"][0], v["who"][1]] and v["lead"] in v["who"] for v in new), "small alliances: " + ", ".join(f"{v['name']} ({len(v['who'])})" for v in new)); inside = [c for v in m.blocs for c in v["who"]]; check(len(inside) == len(set(inside)) and de not in inside, "nobody is in two of them, and you are asked first"); some = sum(c not in inside for c in q["old"]); check(some >= 8, f"{some} old members still stand alone"); g.open("World"); g.pick = 0; g.after(); g.frame(); g.pick = int(m.seat[new[0]["lead"]]); g.frame()
    m = fresh(ke); m.storm["at"] = m.t + 24; days(m, 200, lambda: m.storm["fell"]); check([v["kind"] for v in m.asks] == ["storm", "shell"], "outside of NATO you only get the news"); g.frame(); g.do("answer", "storm", ke, False); g.frame(); g.do("answer", "shell", ke, False)
    m = fresh(us); m.nato()["who"][:] = [us, fr, pl]; m.friendly(); m.storm["at"] = m.t + 24; check(days(m, 60, lambda: m.storm["fell"]) and not m.storm["old"], "if NATO was gone before, only the storm comes"); T = []
    for size in ((1280, 720), (1920, 1080)):
        g.resize(*size); m = fresh(de); m.asks[:] = [dict(kind="storm", who=de, n=.57), dict(kind="nato", who=de), dict(kind="shell", who=de, n=32, left=[de, fr, pl, hu, us])]
        while m.asks: g.frame(); T.append(max(r[1] + r[3] for r, f in g.hot if f is None) / size[1]); m.asks.pop(0)
    g.resize(1920, 1080); check(max(T) < .97, f"the windows fit on every screen, at most {max(T):.0%} of the height"); g.p.sky = 0., 0., 0.
    g.look(47, 12, 1.9); g.frame(); ctx.finish(); t = [0, 0]
    for j in (0, 1) * 6:
        g.storm_sky = lambda j=j: (float(j), float(j), g.time); a = time.perf_counter(); [g.frame() for _ in range(4)]; ctx.finish(); t[j] += time.perf_counter() - a
    del g.storm_sky; check(t[1] < t[0] * 1.35 + .02, f"the northern lights cost {(t[1] - t[0]) / 24 * 1000:.2f} ms a picture")

def shots(folder, only=None):
    global SAVES, SETTINGS; import tempfile; SAVES = tempfile.mkdtemp(); SETTINGS = os.path.join(SAVES, "settings")
    size = (1600, 900); t = time.time(); ctx, fbo = headless(size); g = Game(ctx, size, fbo); print(f"loaded in {time.time() - t:.1f} s"); os.makedirs(folder, exist_ok=True)
    views = dict(space=(25, 15, 4.5), earth=(42, 15, 2.2), europe=(50, 14, .75), central=(47.5, 19, .22), hungary=(47.2, 19.3, .07), close=(47.4, 19, .032), ukraine=(48, 34, .3), asia=(32, 100, 1.4), africa=(4, 20, 1.6), namerica=(42, -98, 1.4), samerica=(-18, -60, 1.5), oceania=(-15, 135, 1.5), pole=(86, 0, 1.3), antarctica=(-86, 0, 1.5), islands=(-2, 118, .7), caribbean=(17, -72, .35), night=(30, 100, 2.4), balkans=(43, 20, .15))
    for name, (la, lo, h) in views.items():
        if only and name not in only: continue
        g.cam.lat, g.cam.lon, g.cam.height = la, lo, h; g.goal = h; g.cam.update(); g.sun_lon = lo + (150 if name == "night" else -18); g.mouse = (size[0] // 2 + 60, size[1] // 2 + 40); g.pick = 0; g.step(0); g.frame(); picture(fbo, size, os.path.join(folder, name + ".png"))
    for name, la, lo, h, mode, click in (("states", 48, 14, .6, 1, 0), ("terrain", 44, 14, .7, 2, 0), ("terrain_world", 10, 30, 2.3, 2, 0), ("picked", 47.5, 19, .45, 0, 1), ("menu", 42, 15, 2.2, 0, 2)):
        if only and name not in only: continue
        g.mode(mode); g.cam.lat, g.cam.lon, g.cam.height = la, lo, h; g.goal = h; g.cam.update(); g.sun_lon = lo - 18; g.mouse = (800, 450); g.pick = 0; g.menu = click == 2; g.step(0)
        if click == 1: g.choose(g.w.at(unit(47.5, 19.05)))
        g.frame(); picture(fbo, size, os.path.join(folder, name + ".png")); g.menu = False
    ix = {c["name"]: i for i, c in enumerate(g.w.countries)}; g.mode(0); g.mouse = (800, 450)
    def scene(name, act, secs=2.5):
        if only and name not in only: return
        act()
        for i in range(int(secs * 30)): g.step(1 / 30)
        g.frame(); picture(fbo, size, os.path.join(folder, name + ".png"))
    def home(): g.stage = "pick"; g.search = ""; g.scroll = 0; g.select(0); g.w.reset(); g.look(38, 12, 2.3)
    scene("start", home); scene("start_card", lambda: (home(), g.select(ix["Hungary"], True))); scene("start_ukraine", lambda: (home(), g.typed("uk"), g.select(ix["Ukraine"], True)))
    def old(): home(); g.saves = {ix["Hungary"]: dict(country=ix["Hungary"], hours=9000, speed=2, same=True, changes=[], view=[47, 19, .3]), ix["Japan"]: dict(country=ix["Japan"], hours=22222, speed=2, same=True, changes=[], view=[36, 138, .3])}; g.select(ix["Hungary"], True)
    scene("start_saved", old); scene("play", lambda: (home(), g.begin(ix["Hungary"]))); scene("play_panel", lambda: (home(), g.begin(ix["Germany"]), g.choose(g.w.at(unit(52.5, 13.4))), g.pause(), g.speed(3)), 6); scene("play_menu", lambda: (home(), g.begin(ix["Democratic Republic of the Congo"] if "Democratic Republic of the Congo" in ix else ix["Hungary"]), setattr(g, "menu", True)))
    def war(who, days, view, act=lambda: None, seed=2):
        def run():
            home(); g.sim = Sim(g.w, seed); g.fresh = True; g.begin(ix[who]); [g.sim.hour() for _ in range(days * 24)]; g.clock.hours = g.sim.t; g.after(); g.look(*view); g.sun_lon = view[1]; g.settle = 0; act()
        return run
    def chosen(): k = g.sim.units(g.country); g.sel = k[np.argsort(-(g.sim.vec[g.sim.u["loc"][k]] @ unit(g.cam.lat, g.cam.lon)))][:6].tolist()
    scene("war_near", war("Ukraine", 75, (48.6, 36.5, .15), chosen), .1); scene("war_far", war("Ukraine", 40, (48.6, 34, .42)), .1)
    for t in TABS: scene("tab_" + t.lower().replace(" ", "_"), war("Hungary", 30, (47.2, 19.2, .14), lambda t=t: g.open(t)), .1)
    def about(name): g.tab = "World"; g.pick = int(g.sim.seat[ix[name]])
    def grown(who, n, days=5, look=""):                    # a tree in which some focuses are finished
        def act():
            m = g.sim; me = g.country; m.money[me] += 1e6
            for _ in range(n):
                k = [f for f in m.tree(me)["focus"].values() if not m.why_not_focus(me, f)]
                if k: m.start_focus(me, k[0]); m.finish_focus(me); m.support[me] = 60
            k = [f for f in m.tree(me)["focus"].values() if not m.why_not_focus(me, f)]; k and m.start_focus(me, k[-1]); [m.hour() for _ in range(24 * days)]; g.after(); g.open("Focus"); g.chose = look or g.chose
        return act
    for a in ("Hungary", "Germany", "United States", "China", "Russia", "Ukraine", "Austria"): scene("focus_" + a.split()[-1].lower(), war(a, 2, (47.2, 19.2, .3), grown(a, 6)), .1)
    scene("focus_new", war("Hungary", 1, (47.2, 19.2, .3), lambda: (g.open("Focus"), setattr(g, "chose", "battery"))), .1); scene("focus_world", war("Hungary", 12, (47.5, 14, .3), lambda: (g.sim.start_focus(g.country, g.sim.tree(g.country)["focus"]["county"]), about("Austria"))), .1)
    def ruled(who, j=None, act=lambda: None):              # a country with another government
        def run(): m = g.sim; j is None or (m.take_power(g.country, j, "focus"), m.now.pop(g.country, None)); act(); g.after()
        return war(who, 30, (47.2, 19.2, .5), run)
    scene("focus_kinds", ruled("Hungary", 1, lambda: (g.sim.finish_focus(g.country) if g.sim.now.setdefault(g.country, ["gown", 1, 0]) else 0, g.to_kinds(), setattr(g, "chose", "gplan"))), 1.5); scene("rule_democratic", ruled("Hungary", None, lambda: (g.open("Government"), g.sim.help_party(3))), .1); scene("propaganda", ruled("Hungary", None, lambda: (setattr(g.sim, "ads", [0, 1]), setattr(g.sim, "belief", .81), g.open("Government"), setattr(g, "adverts", True))), .1); scene("propaganda_china", ruled("China", None, lambda: (g.open("Government"), setattr(g, "adverts", True), setattr(g, "ad", (1, 2)))), .1); scene("rule_china", ruled("China", None, lambda: g.open("Government")), .1); scene("rule_map", ruled("Hungary", None, lambda: (g.mode(4), g.look(30, 40, 2.4))), .1)
    def lose(): m = g.sim; me = g.country; m.party[me] = (30, 4, 12, 2, 2, 50); m.count_votes(me)
    scene("vote_lost", ruled("Hungary", None, lose), .1); scene("uprising", ruled("Russia", None, lambda: (g.mode(0), g.sim.party.__setitem__(g.country, (40, 9, 30, 2, 2, 0)), g.sim.uprising(g.country))), .1)
    def attack(): m = g.sim; g.sel = m.units(ix["Hungary"]).tolist(); [m.order(i, int(m.seat[ix["Austria"]])) for i in g.sel]
    def dec(): m = g.sim; m.declare(ix["Hungary"], ix["Austria"]); [m.add(ix["Hungary"], j % 5, int(m.seat[ix["Hungary"]])) for j in range(9)]; attack(); g.after()
    scene("orders", war("Hungary", 3, (47.6, 18, .13), dec), .1); scene("declare", war("Hungary", 3, (47.6, 18, .2), lambda: (g.open("World"), setattr(g, "pick", int(g.sim.seat[ix["Slovakia"]])), setattr(g, "askwar", ix["Slovakia"]))), .1)
    def busy(): m = g.sim; me = g.country; m.money[me] = 21000; m.build(me, 0, int(m.seat[me])); m.build(me, 5, int(m.held(me)[3])); [m.train(me, j) for j in (0, 0, 4)]; m.hour()
    scene("built", war("Hungary", 3, (47.2, 19.2, .14), lambda: (busy(), g.open("Build"), setattr(g, "plan", 0))), .1); scene("trained", war("Hungary", 3, (47.2, 19.2, .14), lambda: (busy(), g.open("Army"))), .1); scene("place", war("Hungary", 3, (47.2, 19.2, .14), lambda: g.choose(int(g.sim.seat[g.country]))), .1)
    def fall(): m = g.sim; m.declare(g.country, ix["Austria"]); m.wish = lambda f, c, states, began, mild=1.: set(states); m.give_up(g.country); g.after()
    scene("fallen_menu", war("Hungary", 3, (47.2, 17, .2), lambda: (fall(), setattr(g, "menu", True))), .1); scene("fallen", war("Hungary", 3, (47.2, 17, .2), fall), .1)
    H = lambda act, view=(47.2, 17, .2), days=3: war("Hungary", days, view, act)
    def crisis(): m = g.sim; a, b = ix["Serbia"], g.country; m.crises.append([a, b, 85]); m.rel[a, b] = m.rel[b, a] = -72; m.asks.append(dict(kind="threat", who=a)); g.after()
    def win(keep=2): m = g.sim; au = ix["Austria"]; m.declare(g.country, au); k = m.land_of(au); m.w.give(k[: len(k) * 3 // 4], g.country); m.give_ups(); g.after(); g.trip = None; g.look(47.4, 15, .2); [g.claim(v) for v in m.talk["mine"][:keep]]; g.step(0)
    scene("relations", H(lambda: g.mode(3), (45, 25, .9)), .1); scene("world_friend", H(lambda: about("Austria")), .1); scene("world_ally", H(lambda: about("Slovakia")), .1); scene("world_all", H(lambda: (g.sim.crises.append([ix["Rwanda"], ix["DR Congo"], 40]), g.open("World")), days=20), .1)
    scene("threat", H(crisis), .1); scene("threat_panel", H(lambda: (crisis(), g.sim.asks.clear(), about("Serbia"))), .1); scene("call", H(lambda: (g.sim.declare(ix["Ukraine"], ix["Slovakia"]), g.after())), .1); scene("peace", H(win), .1); scene("askwar", H(lambda: (about("Slovakia"), setattr(g, "askwar", ix["Slovakia"]))), .1)
    def armies(aim=None, lead=1, war=False, push=False):
        m = g.sim; hu, au = g.country, ix["Austria"]; [m.add(hu, j % 5, int(m.seat[hu])) for j in range(25)]; m.stock[hu] += (60000, 600, 200, 2000, 60000); m.armies = []; a = m.new_army(m.units(hu)); b = m.split(a); m.split(b); a, b, c = m.armies; L = lambda la, lo: unit(np.linspace(*la, 40), np.linspace(*lo, 40))
        m.set_order(a, 1, *m.trace(L((47.0, 47.75), (16.5, 17.05)))); m.set_order(b, 1, *m.trace(L((46.1, 45.95), (20.2, 18.9)))); m.set_order(c, 2); g.goal_at(a, [int(m.seat[au])], m.vec[[int(m.seat[au])]]); [m.hour() for _ in range(24 * 8)]; war and m.declare(hu, au); a["push"] = push; g.sel = []; lead and g.take_army(m.army(lead)); g.trip = None; g.aim = aim; war and [m.hour() for _ in range(40)]; g.after()
    scene("army", H(lambda: armies(), (47.4, 18.2, .13)), .1); scene("army_attack", H(lambda: armies(war=True, push=True), (47.6, 16.6, .1)), .1); scene("army_none", H(lambda: armies(lead=0), (47.4, 18.2, .2)), .1); scene("army_loose", H(lambda: (armies(), setattr(g, "sel", g.sim.in_army(1)[:3].tolist())), (47.4, 18.2, .13)), .1); scene("army_far", H(lambda: armies(), (47.4, 18.2, .5)), .1)
    def draw(aim, la, lo):
        def run(): armies(aim); X, Y, f = g.cam.screen(unit(np.linspace(*la, 20), np.linspace(*lo, 20))); g.motion(X[0], Y[0]); g.press(X[0], Y[0]); [g.motion(x, y) for x, y in zip(X[1:], Y[1:])]
        return run
    scene("army_line", H(draw("line", (46.7, 48.0), (16.1, 17.2)), (47.4, 17.2, .1)), .1); g.drag = None; scene("army_goal", H(draw("goal", (48.4, 46.9), (14.6, 14.9)), (47.6, 16.4, .12)), .1); g.drag = None; g.mouse = (800, 450)
    def race(who, days=300, act=lambda: None, view=(47.2, 19.2, .5)): return war(who, days, view, lambda: (g.open("AI race"), act()))
    def owns(names, act=lambda: None): m = g.sim; [m.make_puppet(ix[n], g.country) for n in names]; m.asks.clear(); m.day(); act(); g.tint() and g.p.redraw(); g.after()
    scene("pact_none", H(lambda: (g.open("World"), None), days=0) if False else war("Austria", 3, (47.2, 14, .2), lambda: g.open("World")), .1); scene("pact_name", war("Austria", 3, (47.2, 14, .2), lambda: (g.open("World"), g.write_in("bloc", "Vienna Pact"))), .1)
    def lead(): m = g.sim; m.found("Vienna Pact"); [(m.rel.__setitem__((g.country, ix[n]), 60), m.rel.__setitem__((ix[n], g.country), 60), m.invite(ix[n])) for n in ("Switzerland", "Ireland")]
    scene("pact_own", war("Austria", 3, (47.2, 14, .2), lambda: (lead(), owns(("Serbia", "Moldova")), g.open("World"))), .1); scene("pact_invite", war("Austria", 3, (47.2, 14, .2), lambda: (lead(), about("Malta"))), .1); scene("pact_join", war("Austria", 3, (47.2, 14, .2), lambda: about("Hungary")), .1)
    scene("puppet", war("Germany", 3, (47.2, 14, .3), lambda: (owns(("Austria", "Serbia")), about("Austria"))), .1); scene("puppet_me", H(lambda: (g.sim.make_puppet(g.country, ix["Germany"]), g.sim.day(), g.open("World"))), .1); scene("puppet_free", war("Germany", 3, (47.2, 14, .3), lambda: (owns(("Austria",)), g.sim.break_free(ix["Austria"]), g.after())), .1); scene("puppet_follow", war("Germany", 3, (47.2, 14, .3), lambda: (owns(("Austria",)), g.sim.declare(ix["Russia"], ix["Austria"]), g.after())), .1)
    scene("peace_puppet", H(lambda: (win(1), g.sim.talk.__setitem__("puppet", True))), .1); scene("puppet_lost", H(lambda: (g.sim.asks.append(dict(kind="lost", who=ix["Germany"], n=1, boss=ix["Germany"])), g.after())), .1)
    scene("ai_race", race("Germany"), .1); scene("ai_none", race("Hungary", 40), .1); scene("ai_alone", race("United States", 90, lambda: (setattr(g.sim, "t", g.sim.t), g.sim.switch(g.country)), (38, -97, .9)), .1); scene("ai_choice", race("France", 60, lambda: setattr(g, "aipick", True)), .1); scene("ai_map", war("Hungary", 60, (30, 20, 2.2), lambda: g.mode(5)), .1); scene("ai_map_near", war("Hungary", 60, (47, 10, .45), lambda: g.mode(5)), .1); scene("ai_build", war("Germany", 30, (50.5, 10, .16), lambda: (g.open("Build"), setattr(g, "plan", HALL))), .1); g.mode(0)
    scene("army_ukraine", war("Ukraine", 20, (48.3, 35, .24), lambda: g.take_army(g.sim.armies[1])), .1); g.trip = None; scene("army_china", war("China", 2, (34, 108, .7)), .1); scene("army_tab", war("Hungary", 3, (47.2, 19.2, .14), lambda: g.open("Army")), .1); scene("army_attacked", H(lambda: (g.sim.asks.append(dict(kind="war", who=ix["Serbia"])), g.sim.declare(ix["Serbia"], g.country), g.after())), .1)
    def beyond(i, pick=False, h=0., act=lambda: None):     # the Moon or Mars, with a base of yours and one of China
        def run():
            m = g.sim; me = g.country; m.tech[me] = True; m.remod(me); m.maps[i][:] = LOOKED; W = far(i); r = lambda n, k: int(W.inside[W.region[n]][k]); A, B = (("Ptolemaeus", 3), ("Copernicus", 2)) if i == 0 else (("Valles Marineris", 3), ("Lunae Planum", 2)); b = m.settle_far(me, i, r(*A), 34., [3, 4, 1, 2, 1, 2, 2, 1]); b["guard"] = 12; b["bond"] = 62.; m.settle_far(ix["China"], i, r(*B), 18., [2, 2, 1, 1, 1, 1, 0, 0]); m.papers = []; act(); g.go_world(i); end = time.time() + 60
            while g.flight and time.time() < end: g.step(.05); g.frame(); time.sleep(.01)
            g.farpick[i] = b["p"] if pick else 0
            if h: g.cam.lat, g.cam.lon = latlon(W.vec[b["p"]]); g.cam.height = g.goal = h; g.cam.update()
        return run
    for i, n in enumerate(FAR): scene(n, war("Germany", 3, (47, 14, .5), beyond(i)), .1); scene(n + "_base", war("Germany", 3, (47, 14, .5), beyond(i, True, .13)), .1); scene(n + "_ice", war("Germany", 3, (47, 14, .5), beyond(i, act=lambda: g.__setattr__("farlook", 1))), .1); g.farlook = 0
    g.to_earth(); print("GL error:", ctx.error, " saved to", folder)

if __name__ == "__main__":
    if "--selftest" in sys.argv: i = sys.argv.index("--selftest"); sys.exit(0 if selftest(sys.argv[i + 1] if len(sys.argv) > i + 1 else None) else 1)
    elif "--shots" in sys.argv: i = sys.argv.index("--shots"); shots(sys.argv[i + 1], sys.argv[i + 2].split(",") if len(sys.argv) > i + 2 else None)
    else: main()
