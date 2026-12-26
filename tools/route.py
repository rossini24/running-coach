"""Calcola un percorso a piedi (OSRM, OpenStreetMap) passando per dei punti, con il profilo altimetrico.
Richieste in percorso/req/<nome>.json: {"name": "...", "points": [{"q": "Capanna Mara, Erba"} | {"lat": .., "lon": ..}, ...]}
Scrive percorso/<nome>.json con traccia, quote, distanza, dislivello e i punti trovati. Gira su GitHub Actions."""
import glob, json, math, os, time, urllib.parse, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = {"User-Agent": "running-coach (github.com/rossini24/running-coach)"}
def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return json.load(r)
def geocode(q):
    time.sleep(1.1)
    res = get("https://nominatim.openstreetmap.org/search?format=json&limit=1&q=" + urllib.parse.quote(q))
    if not res: raise SystemExit("non trovo: " + q)
    return float(res[0]["lat"]), float(res[0]["lon"]), res[0]["display_name"]
def dist(a, b):
    t = math.pi / 180; dl = (b[0]-a[0])*t; dn = (b[1]-a[1])*t
    x = math.sin(dl/2)**2 + math.cos(a[0]*t)*math.cos(b[0]*t)*math.sin(dn/2)**2
    return 12742000*math.asin(math.sqrt(min(1, x)))
for f in sorted(glob.glob(os.path.join(ROOT, "percorso/req/*.json"))):
    req = json.load(open(f)); pts = []
    for p in req["points"]:
        if "lat" in p: pts.append((p["lat"], p["lon"], p.get("name", "")))
        else:
            la, lo, dn = geocode(p["q"]); pts.append((la, lo, p.get("name") or p["q"])); print(p["q"], "→", la, lo, dn)
    url = "https://routing.openstreetmap.de/routed-foot/route/v1/foot/" + ";".join(f"{lo},{la}" for la, lo, _ in pts) + "?overview=full&geometries=geojson&steps=true"
    R = get(url); r = R["routes"][0]
    for w, p in zip(R["waypoints"], pts): print("  punto", p[2], "agganciato a", round(w["distance"]), "m dal sentiero", w.get("name"))
    C = [(c[1], c[0]) for c in r["geometry"]["coordinates"]]
    # cime fuori dal grafo pedonale (sentieri ripidi non mappati come percorribili): andata e ritorno in linea retta dal punto agganciato
    for w, p in zip(R["waypoints"], pts):
        if w["distance"] > 50:
            sn = (w["location"][1], w["location"][0]); k = min(range(len(C)), key=lambda i: dist(C[i], sn))
            C = C[:k + 1] + [(p[0], p[1]), C[k]] + C[k + 1:]
            print("  aggiunta andata e ritorno verso", p[2])
    # quota ogni ~50 m
    cum = [0]
    for i in range(1, len(C)): cum.append(cum[-1] + dist(C[i-1], C[i]))
    idx = [0]; nx = 50
    for i, d in enumerate(cum):
        if d >= nx: idx.append(i); nx += 50
    if idx[-1] != len(C)-1: idx.append(len(C)-1)
    ele = []
    for k in range(0, len(idx), 100):
        s = idx[k:k+100]; time.sleep(1)
        e = get("https://api.open-meteo.com/v1/elevation?latitude=" + ",".join(f"{C[i][0]:.5f}" for i in s) + "&longitude=" + ",".join(f"{C[i][1]:.5f}" for i in s))
        ele += e["elevation"]
    sm = [sum(ele[max(0, i-2):i+3]) / len(ele[max(0, i-2):i+3]) for i in range(len(ele))]
    up = sum(max(0, sm[i]-sm[i-1]) for i in range(1, len(sm))); dn = sum(max(0, sm[i-1]-sm[i]) for i in range(1, len(sm)))
    steps = [{"name": s.get("name") or "", "km": round(s["distance"]/1000, 2)} for l in r["legs"] for s in l["steps"] if s["distance"] > 80]
    pe = get("https://api.open-meteo.com/v1/elevation?latitude=" + ",".join(f"{la:.5f}" for la, lo, _ in pts) + "&longitude=" + ",".join(f"{lo:.5f}" for la, lo, _ in pts))["elevation"]
    print("  quote dei punti:", list(zip([n for _, _, n in pts], pe)))
    out = {"name": req["name"], "km": round(cum[-1]/1000, 2), "up": round(up), "down": round(dn), "max": round(max(ele)), "min": round(min(ele)),
           "points": [{"lat": la, "lon": lo, "name": n} for la, lo, n in pts],
           "track": [[round(la, 5), round(lo, 5)] for la, lo in C], "profile": [[round(cum[i]/1000, 3), round(e)] for i, e in zip(idx, ele)], "steps": steps}
    slug = os.path.basename(f)[:-5]
    json.dump(out, open(os.path.join(ROOT, f"percorso/{slug}.json"), "w"), ensure_ascii=False)
    print(slug, out["km"], "km", out["up"], "m D+", "quota max", out["max"])
