"""Sincronizzazione automatica Garmin -> data.json + tracks.enc (gira su GitHub Actions).

Variabili d'ambiente (segreti di GitHub):
  STATE_KEY      chiave con cui i token Garmin sono cifrati in garmin.enc
  GARMIN_TOKENS  (solo la prima volta) i token esportati dal PC con esporta_token.py
  MAP_PW         password della mappa, per aggiungere le tracce nuove a tracks.enc

Scrive solo numeri e dati: i commenti del coach li aggiunge Claude.
"""
import base64, json, math, os, sys, tempfile, time
from datetime import date, datetime, timedelta, timezone

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from garminconnect import Garmin

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data.json")
TRACKS = os.path.join(ROOT, "tracks.enc")
TOKENS = os.path.join(ROOT, "garmin.enc")
from zoneinfo import ZoneInfo
ROME = ZoneInfo("Europe/Rome")


# ---------------------------------------------------------------- cifratura
def _key(pw, salt, it=150000):
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=it).derive(pw.encode())


def enc(obj, pw):
    salt, iv = os.urandom(16), os.urandom(12)
    ct = AESGCM(_key(pw, salt)).encrypt(iv, json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode(), None)
    b = lambda x: base64.b64encode(x).decode()
    return {"v": 1, "it": 150000, "salt": b(salt), "iv": b(iv), "ct": b(ct)}


def dec(e, pw):
    d = lambda x: base64.b64decode(x)
    return json.loads(AESGCM(_key(pw, d(e["salt"]), e["it"])).decrypt(d(e["iv"]), d(e["ct"]), None))


# ---------------------------------------------------------------- login
def login():
    key = os.environ["STATE_KEY"]
    tdir = tempfile.mkdtemp()
    if os.path.exists(TOKENS):
        files = dec(json.load(open(TOKENS)), key)
    else:
        files = json.loads(base64.b64decode(os.environ["GARMIN_TOKENS"]))
    for name, content in files.items():
        with open(os.path.join(tdir, name), "w") as f:
            f.write(content)
    g = Garmin()
    g.login(tdir)
    return g, tdir, key


def save_tokens(g, tdir, key):
    try:
        g.client.dump(tdir)
    except Exception as e:
        print("dump token:", e)
    files = {n: open(os.path.join(tdir, n)).read() for n in os.listdir(tdir) if n.endswith(".json")}
    json.dump(enc(files, key), open(TOKENS, "w"))


def safe(fn, *a, **k):
    try:
        return fn(*a, **k)
    except Exception as e:
        print("  !", getattr(fn, "__name__", fn), type(e).__name__, e)
        return None


r = lambda x, n=0: None if x is None else (round(x, n) if n else int(round(x)))
pace = lambda v: r(1000 / v) if v and v > 0.3 else None
SPORT = {"running": "run", "trail_running": "run", "treadmill_running": "run", "track_running": "run", "street_running": "run",
         "walking": "walk", "hiking": "hike", "cycling": "bike", "road_biking": "bike", "mountain_biking": "bike",
         "lap_swimming": "swim", "open_water_swimming": "swim", "swimming": "swim"}


# ---------------------------------------------------------------- attività
def detail(g, aid, name):
    att = safe(g.get_activity, aid) or {}
    s = att.get("summaryDTO", att)
    sp = safe(g.get_activity_splits, aid) or {}
    laps = sp.get("lapDTOs", []) if isinstance(sp, dict) else []
    zb = safe(g.get_activity_hr_in_timezones, aid) or []
    m = safe(g.get_activity_weather, aid) or {}
    det = safe(g.get_activity_details, aid, 2000, 6000) or {}
    keys = {d["metricsIndex"]: d["key"] for d in det.get("metricDescriptors") or []}
    rows = det.get("activityDetailMetrics") or []
    step = max(1, len(rows) // 85)
    C = [{keys.get(i): v for i, v in enumerate(x.get("metrics") or []) if v is not None} for x in rows[::step]]
    sm = {"km": r(s.get("distance", 0) / 1000, 2), "s": r(s.get("duration")), "mov": r(s.get("movingDuration")), "hr": r(s.get("averageHR")),
          "mx": r(s.get("maxHR")), "up": r(s.get("elevationGain")), "dn": r(s.get("elevationLoss")), "cad": r(s.get("averageRunCadence")),
          "st": r(s.get("strideLength")), "gct": r(s.get("groundContactTime")), "vo": r(s.get("verticalOscillation"), 1), "vr": r(s.get("verticalRatio"), 1),
          "w": r(s.get("averagePower")), "np": r(s.get("normalizedPower")), "te": r(s.get("trainingEffect"), 1), "ate": r(s.get("anaerobicTrainingEffect"), 1),
          "lab": s.get("trainingEffectLabel"), "load": r(s.get("activityTrainingLoad")), "cal": r(s.get("calories")), "temp": r(s.get("averageTemperature")),
          "gap": pace(s.get("avgGradeAdjustedSpeed")), "stam": r(s.get("endPotentialStamina")), "bb": r(s.get("differenceBodyBattery")), "vo2": None}
    L = [{"k": r(l.get("distance", 0) / 1000, 2), "s": r(l.get("duration")), "p": pace(l.get("averageSpeed")), "gap": pace(l.get("avgGradeAdjustedSpeed")),
          "hr": r(l.get("averageHR")), "mx": r(l.get("maxHR")), "cad": r(l.get("averageRunCadence")), "st": r(l.get("strideLength")),
          "gct": r(l.get("groundContactTime")), "vo": r(l.get("verticalOscillation"), 1), "w": r(l.get("averagePower")), "up": r(l.get("elevationGain")),
          "dn": r(l.get("elevationLoss")), "t": r(l.get("averageTemperature")), "i": "INT"} for l in laps]
    wx = {"c": r((m["temp"] - 32) * 5 / 9) if m.get("temp") is not None else None, "h": m.get("relativeHumidity"),
          "w": r(m["windSpeed"] * 1.609) if m.get("windSpeed") is not None else None, "d": (m.get("weatherTypeDTO") or {}).get("desc")}
    tot = (C[-1].get("sumDistance", 0) / 1000) if C else 0
    ser = {k: [] for k in ["d", "p", "hr", "el", "cad", "lat", "lon", "gct", "w"]}
    for c in C:  # privacy: niente primi e ultimi 400 m nella pagina pubblica
        d = c.get("sumDistance", 0) / 1000
        if d < 0.4 or d > tot - 0.4:
            continue
        ser["d"].append(round(d, 3)); ser["p"].append(pace(c.get("directSpeed"))); ser["hr"].append(r(c.get("directHeartRate")))
        ser["el"].append(r(c.get("directElevation"), 1)); ser["cad"].append(r(c.get("directRunCadence")))
        ser["lat"].append(round(c["directLatitude"], 5) if c.get("directLatitude") else None)
        ser["lon"].append(round(c["directLongitude"], 5) if c.get("directLongitude") else None)
        ser["gct"].append(r(c.get("directGroundContactTime"))); ser["w"].append(r(c.get("directPower")))
    st = s.get("startTimeLocal") or att.get("summaryDTO", {}).get("startTimeLocal") or ""
    doc = {"id": str(aid), "date": st[:10], "time": st[11:16], "name": name, "sum": sm, "laps": L,
           "zones": [r(z.get("secsInZone")) for z in zb], "zlow": [z.get("zoneLowBoundary") for z in zb], "wx": wx, "ser": ser}
    poly = [[p["lat"], p["lon"]] for p in ((det.get("geoPolylineDTO") or {}).get("polyline") or []) if p.get("lat") is not None]
    return doc, poly


def dist(a, b):
    t = math.pi / 180; dl = (b[0] - a[0]) * t; dn = (b[1] - a[1]) * t
    x = math.sin(dl / 2) ** 2 + math.cos(a[0] * t) * math.cos(b[0] * t) * math.sin(dn / 2) ** 2
    return 12742000 * math.asin(math.sqrt(min(1, x)))


def rdp(P, eps=3.0):
    if len(P) < 3:
        return P
    la0 = P[0][0]; kc = 111320 * math.cos(la0 * math.pi / 180)
    Q = [((p[1] - P[0][1]) * kc, (p[0] - la0) * 111320) for p in P]
    keep = [False] * len(P); keep[0] = keep[-1] = True; st = [(0, len(P) - 1)]
    while st:
        i, j = st.pop(); ax, ay = Q[i]; bx, by = Q[j]; dx, dy = bx - ax, by - ay; Ln = math.hypot(dx, dy)
        m, mi = -1, None
        for t in range(i + 1, j):
            px, py = Q[t]
            d = abs(dy * px - dx * py + bx * ay - by * ax) / Ln if Ln > 1e-6 else math.hypot(px - ax, py - ay)
            if d > m: m, mi = d, t
        if m > eps:
            keep[mi] = True; st += [(i, mi), (mi, j)]
    return [p for p, k in zip(P, keep) if k]


def encpoly(P):
    out = []; pl = pn = 0
    for la, lo in P:
        a, b = round(la * 1e5), round(lo * 1e5)
        for v in (a - pl, b - pn):
            v = ~(v << 1) if v < 0 else v << 1
            while v >= 0x20:
                out.append(chr((0x20 | (v & 0x1F)) + 63)); v >>= 5
            out.append(chr(v + 63))
        pl, pn = a, b
    return "".join(out)


REG = [(45.767, 9.256, "Brianza", "Italia"), (45.597, 12.872, "Caorle", "Italia"), (43.591, 7.126, "Antibes", "Francia"),
       (35.67, 139.703, "Tokyo", "Giappone"), (43.73, 7.354, "Nizza e Monaco", "Francia"), (26.219, 127.672, "Okinawa", "Giappone"),
       (45.47, 9.19, "Milano", "Italia"), (45.695, 6.92, "La Thuile", "Italia"), (51.525, -0.124, "Londra", "Regno Unito"), (45.046, 6.694, "Bardonecchia", "Italia")]


def region(P):
    la = sum(p[0] for p in P) / len(P); lo = sum(p[1] for p in P) / len(P)
    best = min(REG, key=lambda x: (x[0] - la) ** 2 + (x[1] - lo) ** 2)
    return (best[2], best[3]) if (best[0] - la) ** 2 + (best[1] - lo) ** 2 <= 0.5 else ("Altrove", "")


# ---------------------------------------------------------------- salute
LEVEL = {"POOR": "Scarsa", "LOW": "Bassa", "MODERATE": "Moderata", "HIGH": "Alta", "PRIME": "Ottimale"}
STATUS = {"PRODUCTIVE": "Produttivo", "MAINTAINING": "Mantenimento", "RECOVERY": "Recupero", "PEAKING": "Picco", "UNPRODUCTIVE": "Improduttivo",
          "DETRAINING": "Disallenamento", "OVERREACHING": "Sovraccarico", "STRAINED": "Affaticato", "NO_STATUS": "Nessuno stato"}
BAL = {"AEROBIC_HIGH_FOCUS": "Focus aerobico alto", "AEROBIC_LOW_FOCUS": "Focus aerobico basso", "ANAEROBIC_FOCUS": "Focus anaerobico",
       "BALANCED": "Bilanciato", "AEROBIC_LOW_SHORTAGE": "Manca carico facile", "AEROBIC_HIGH_SHORTAGE": "Manca carico aerobico intenso",
       "ANAEROBIC_SHORTAGE": "Manca carico anaerobico"}
HRVS = {"BALANCED": ("In equilibrio", "B"), "UNBALANCED": ("Sbilanciata", "U"), "LOW": ("Bassa", "L"), "POOR": ("Scarsa", "P")}
QUAL = {"EXCELLENT": "Eccellente", "GOOD": "Buono", "FAIR": "Discreto", "POOR": "Scarso"}
hm = lambda ms: datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%H:%M") if ms else None  # i timestamp "Local" sono già locali


def health(g, D, today):
    H = D["health"]; t = {"date": today}
    yday = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
    raw = safe(g.get_sleep_data, today) or {}
    sl = raw.get("dailySleepDTO") or {}
    # pisolini: Garmin li tiene separati dalla notte (es. torni a dormire dopo esserti alzato)
    naps = []
    for k, v in raw.items():
        if "nap" in k.lower() and isinstance(v, list):
            for x in v:
                a, b = x.get("napStartTimestampLocal") or x.get("startTimestampLocal"), x.get("napEndTimestampLocal") or x.get("endTimestampLocal")
                sec = x.get("napTimeSec") or x.get("napTimeSeconds") or ((b - a) / 1000 if a and b else 0)
                if sec: naps.append({"start": hm(a) if isinstance(a, (int, float)) else str(a)[11:16], "end": hm(b) if isinstance(b, (int, float)) else str(b)[11:16], "min": r(sec / 60)})
    if not naps and sl.get("napTimeSeconds"):
        naps.append({"start": None, "end": None, "min": r(sl["napTimeSeconds"] / 60)})
    if sl.get("sleepTimeSeconds"):
        sc = sl.get("sleepScores") or {}; mins = lambda k: r((sl.get(k) or 0) / 60)
        tot = mins("sleepTimeSeconds")
        t["night"] = {"start": hm(sl.get("sleepStartTimestampLocal")), "end": hm(sl.get("sleepEndTimestampLocal")), "min": tot,
                      "need": (sl.get("sleepNeed") or {}).get("actual"), "score": (sc.get("overall") or {}).get("value"),
                      "q": QUAL.get((sc.get("overall") or {}).get("qualifierKey"), ""), "deep": mins("deepSleepSeconds"), "light": mins("lightSleepSeconds"),
                      "rem": mins("remSleepSeconds"), "awake": mins("awakeSleepSeconds"), "remPct": (sc.get("remPercentage") or {}).get("value"),
                      "deepPct": (sc.get("deepPercentage") or {}).get("value"), "wakes": sl.get("awakeCount"), "resp": r(sl.get("averageRespirationValue")),
                      "hr": r(sl.get("avgHeartRate")), "stress": r(sl.get("avgSleepStress")), "note": "",
                      "naps": naps, "napMin": sum(x["min"] or 0 for x in naps)}
    hv = safe(g.get_hrv_data, today) or {}; hv = hv.get("hrvSummary", hv) if isinstance(hv, dict) else {}
    b = hv.get("baseline") or {}
    hs = HRVS.get(hv.get("status"), (hv.get("status") or "", None))
    if hv:
        t["hrv"] = {"night": hv.get("lastNightAvg"), "high": hv.get("lastNight5MinHigh"), "week": hv.get("weeklyAvg"),
                    "lo": b.get("balancedLow"), "hi": b.get("balancedUpper"), "status": hs[0]}
    st = safe(g.get_stats, today) or {}; sy = safe(g.get_stats, yday) or {}
    t["rhr"] = st.get("restingHeartRate"); t["rhr7"] = st.get("lastSevenDaysAvgRestingHeartRate")
    t["bb"] = {"wake": st.get("bodyBatteryAtWakeTime"), "high": st.get("bodyBatteryHighestValue"), "low": st.get("bodyBatteryLowestValue"),
               "now": st.get("bodyBatteryMostRecentValue"), "charged": st.get("bodyBatteryChargedValue")}
    rd = safe(g.get_training_readiness, today) or []
    rd = rd[0] if isinstance(rd, list) and rd else (rd if isinstance(rd, dict) else {})
    if rd:
        rec = r((rd.get("recoveryTime") or 0) / 60)
        t["ready"] = {"score": rd.get("score"), "level": LEVEL.get(rd.get("level"), rd.get("level")),
                      "why": f"Recupero residuo circa {rec} ore." if rec else "Recupero completo.", "recH": rec,
                      "f": [["Sonno", rd.get("sleepScoreFactorPercent")], ["Recupero", rd.get("recoveryTimeFactorPercent")], ["Carico", rd.get("acwrFactorPercent")],
                            ["Stress", rd.get("stressHistoryFactorPercent")], ["HRV", rd.get("hrvFactorPercent")], ["Storico sonno", rd.get("sleepHistoryFactorPercent")]]}
    ts = safe(g.get_training_status, today) or {}
    vo = ((ts.get("mostRecentVO2Max") or {}).get("generic") or {})
    if vo.get("vo2MaxPreciseValue"):
        t["vo2"] = vo["vo2MaxPreciseValue"]
        if not H["vo2"] or H["vo2"][-1][1] != t["vo2"]:
            H["vo2"].append([vo.get("calendarDate"), t["vo2"]])
    for dv in ((ts.get("mostRecentTrainingStatus") or {}).get("latestTrainingStatusData") or {}).values():
        a = dv.get("acuteTrainingLoadDTO") or {}
        H["status"] = {"label": STATUS.get((dv.get("trainingStatusFeedbackPhrase") or "").rsplit("_", 1)[0], "—"),
                       "acwr": a.get("dailyAcuteChronicWorkloadRatio"), "acute": a.get("dailyTrainingLoadAcute"), "chronic": a.get("dailyTrainingLoadChronic")}
    for bl in ((ts.get("mostRecentTrainingLoadBalance") or {}).get("metricsTrainingLoadBalanceDTOMap") or {}).values():
        lo, hi, an = r(bl.get("monthlyLoadAerobicLow")), r(bl.get("monthlyLoadAerobicHigh")), r(bl.get("monthlyLoadAnaerobic"))
        H["balance"] = {"lo": lo, "hi": hi, "an": an, "note": BAL.get(bl.get("trainingBalanceFeedbackPhrase"), ""),
                        "tip": f"Aerobico basso {lo} (fascia {bl.get('monthlyLoadAerobicLowTargetMin')}-{bl.get('monthlyLoadAerobicLowTargetMax')}), "
                               f"alto {hi} ({bl.get('monthlyLoadAerobicHighTargetMin')}-{bl.get('monthlyLoadAerobicHighTargetMax')}), "
                               f"anaerobico {an} ({bl.get('monthlyLoadAnaerobicTargetMin')}-{bl.get('monthlyLoadAnaerobicTargetMax')})."}
    if sy:
        t["yesterday"] = {"date": yday, "steps": sy.get("totalSteps"), "kcal": r(sy.get("totalKilocalories")), "active": r(sy.get("activeKilocalories")),
                          "stress": sy.get("averageStressLevel"), "intMin": (sy.get("moderateIntensityMinutes") or 0) + (sy.get("vigorousIntensityMinutes") or 0),
                          "floors": r(sy.get("floorsAscended")), "bbLow": sy.get("bodyBatteryLowestValue")}
    old = H.get("today") or {}
    if old.get("date") == today:  # non perdere le note scritte dal coach
        if old.get("night", {}).get("note") and t.get("night"):
            t["night"]["note"] = old["night"]["note"]
        if old.get("ready", {}).get("why") and t.get("ready") and old["ready"].get("score") == t["ready"].get("score"):
            t["ready"]["why"] = old["ready"]["why"]
    H["today"] = {**old, **t}
    n = t.get("night") or {}
    row = [today, (t.get("hrv") or {}).get("night"), b.get("balancedLow"), b.get("balancedUpper"), (n.get("min") or 0) + (n.get("napMin") or 0) or None, n.get("score"),
           n.get("deep"), n.get("rem"), n.get("start"), None, (t.get("ready") or {}).get("score"), t.get("rhr"), hs[1]]
    H["rows"] = [x for x in H["rows"] if x[0] != today] + [row]
    for x in H["rows"]:
        if x[0] == yday and sy:
            x[9] = sy.get("averageStressLevel"); x[11] = x[11] or sy.get("restingHeartRate")
    H["rows"].sort(key=lambda x: x[0])


# ---------------------------------------------------------------- main
def main():
    g, tdir, key = login()
    try:
        D = json.load(open(DATA))
        known = {str(x[0]) for x in D["history"]["rows"]}
        acts = safe(g.get_activities, 0, 20) or []
        new = [a for a in acts if str(a["activityId"]) not in known]
        tracks = None
        mpw = os.environ.get("MAP_PW")
        for a in reversed(new):
            aid = str(a["activityId"]); tk = (a.get("activityType") or {}).get("typeKey", "")
            sport = SPORT.get(tk, "other"); st = a.get("startTimeLocal", "")
            print("nuova attività", aid, tk, st)
            D["history"]["rows"].append([aid, st[:10], st[11:16], a.get("activityName"), sport, r((a.get("distance") or 0) / 1000, 2),
                                         r(a.get("duration")), r(a.get("averageHR")), r(a.get("maxHR")), r(a.get("elevationGain")),
                                         a.get("trainingEffectLabel"), r(a.get("aerobicTrainingEffect"), 1)])
            if sport in ("run", "walk", "hike", "bike"):
                doc, poly = detail(g, aid, a.get("activityName"))
                if sport == "run":
                    D["details"][aid] = doc
                    D["state"]["detailIds"] = [aid] + [x for x in D["state"]["detailIds"] if x != aid]
                if poly and mpw:
                    if tracks is None:
                        tracks = dec(json.load(open(TRACKS)), mpw)
                    # togli solo i punti isolati sballati, non i buchi del segnale
                    Q = [p for i, p in enumerate(poly) if not (0 < i < len(poly) - 1 and dist(poly[i - 1], p) > 200
                                                             and dist(p, poly[i + 1]) > 200 and dist(poly[i - 1], poly[i + 1]) < 200)]
                    if len(Q) >= 10:
                        rg, co = region(Q)
                        km = sum(dist(Q[i - 1], Q[i]) for i in range(1, len(Q))) / 1000
                        tracks["acts"] = [x for x in tracks["acts"] if x["id"] != aid] + [{"id": aid, "d": st[:10], "t": st[11:16], "n": a.get("activityName"),
                            "s": sport, "km": r((a.get("distance") or 0) / 1000, 2) or round(km, 2), "sec": r(a.get("duration")), "r": rg, "c": co, "p": encpoly(rdp(Q))}]
                        tracks["acts"].sort(key=lambda x: (x["d"], x["t"]))
            D.setdefault("auto", {}).setdefault("pending", [])
            if aid not in D["auto"]["pending"]:
                D["auto"]["pending"].append(aid)
        D["history"]["rows"].sort(key=lambda x: (x[1], x[2]), reverse=True)
        if tracks is not None:
            json.dump(enc(tracks, mpw), open(TRACKS, "w"))
        now = datetime.now(timezone.utc).astimezone(ROME)
        today = now.date().isoformat()
        health(g, D, today)
        D.setdefault("auto", {})["synced"] = now.strftime("%Y-%m-%d %H:%M")
        D["state"]["updated"] = now.strftime("%Y-%m-%d %H:%M")
        json.dump(D, open(DATA, "w"), ensure_ascii=False, separators=(",", ":"))
        print("ok:", len(new), "attività nuove")
    finally:
        save_tokens(g, tdir, key)


if __name__ == "__main__":
    main()
