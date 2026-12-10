"""Crea su Garmin Connect gli allenamenti messi in workouts/queue/*.json e li mette nel calendario
(così arrivano all'orologio alla prossima sincronizzazione). Gira su GitHub Actions, senza PC.

Formato di una richiesta:
{"name": "...", "date": "AAAA-MM-GG", "description": "...",
 "steps": [{"type": "warmup", "km": 2},
           {"repeat": 5, "steps": [{"type": "interval", "km": 1, "pace": ["4:15", "4:10"]},
                                   {"type": "recovery", "sec": 120}]},
           {"type": "cooldown", "km": 1.5}]}
Ogni passo: type warmup|interval|recovery|cooldown, durata con "km" oppure "sec",
obiettivo facoltativo "pace": [lento, veloce] oppure "hr": [min, max], "note".
"""
import glob, json, os, shutil, sys
import garminconnect.workout as w

sys.path.insert(0, os.path.dirname(__file__))
from garmin_sync import login, save_tokens, ROOT  # noqa: E402

TYPES = {"warmup": (1, "warmup"), "cooldown": (2, "cooldown"), "interval": (3, "interval"), "recovery": (4, "recovery"), "rest": (5, "rest")}


def mps(p):
    m, s = p.split(":")
    return w.pace_to_mps(int(m), int(s), "km")


def step(sp, order):
    tgt = None
    if sp.get("pace"):
        a, b = sorted(mps(x) for x in sp["pace"])
        tgt = w.PaceTarget(lower_limit=a, upper_limit=b)
    elif sp.get("hr"):
        tgt = w.HeartRateTarget(lower_limit=min(sp["hr"]), upper_limit=max(sp["hr"])) if hasattr(w, "HeartRateTarget") else None
    if sp.get("km"):
        st = w.create_targeted_distance_interval_step(float(sp["km"]) * 1000, order, tgt)
    else:
        st = w.create_targeted_interval_step(float(sp.get("sec", 60)), order, tgt) if hasattr(w, "create_targeted_interval_step") else w.create_interval_step(float(sp.get("sec", 60)), order)
    tid, key = TYPES.get(sp.get("type", "interval"), TYPES["interval"])
    st.stepType = {"stepTypeId": tid, "stepTypeKey": key, "displayOrder": tid}
    if sp.get("note"):
        st.description = sp["note"]
    return st


def build(req):
    n = [0]

    def nxt():
        n[0] += 1
        return n[0]

    def conv(lst):
        out = []
        for sp in lst:
            if "repeat" in sp:
                o = nxt()
                out.append(w.create_repeat_group(int(sp["repeat"]), conv(sp["steps"]), o, skip_last_rest_step=sp.get("skip_last_rest", False)))
            else:
                out.append(step(sp, nxt()))
        return out

    est = int(req.get("minutes", 60) * 60)
    wo = w.RunningWorkout(workoutName=req["name"][:60], estimatedDurationInSecs=est, description=req.get("description"),
                          workoutSegments=[w.WorkoutSegment(segmentOrder=1, sportType={"sportTypeId": 1, "sportTypeKey": "running"}, workoutSteps=conv(req["steps"]))])
    return wo.model_dump(exclude_none=True)


def main():
    files = sorted(glob.glob(os.path.join(ROOT, "workouts/queue/*.json")))
    if not files:
        print("nessuna richiesta")
        return
    g, tdir, key = login()
    try:
        for f in files:
            req = json.load(open(f))
            try:
                res = g.upload_workout(build(req))
                wid = res.get("workoutId")
                req["workoutId"] = wid
                if req.get("date") and wid:
                    g.schedule_workout(wid, req["date"])
                req["esito"] = "creato" + (" e messo in calendario il " + req["date"] if req.get("date") else "")
                print(os.path.basename(f), "→", wid, req["esito"])
            except Exception as e:
                req["esito"] = f"errore: {type(e).__name__}: {e}"
                print(os.path.basename(f), req["esito"])
            json.dump(req, open(f, "w"), ensure_ascii=False, indent=1)
            shutil.move(f, os.path.join(ROOT, "workouts/done", os.path.basename(f)))
    finally:
        save_tokens(g, tdir, key)


if __name__ == "__main__":
    main()
