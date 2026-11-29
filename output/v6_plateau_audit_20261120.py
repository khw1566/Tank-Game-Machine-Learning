"""Read-only audit of V6-1 records; never connects to or controls training."""
import base64
import collections
import csv
import json
import pathlib
import statistics
import struct

ROOT = pathlib.Path(__file__).resolve().parent
RUN = pathlib.Path(r"C:\Users\work\AppData\Local\TankGameML\training\runs\V6-1")
CUTOFF = 5_400_004


def rows(name):
    with (RUN / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


scenario = {r["uid"]: r for r in rows("scenario_progress.csv")}
episodes = [r for r in rows("progress.csv")
            if r["tank"] == "tiger1" and r["stage"] == "v6_1v1"
            and int(r["global_step"]) <= CUTOFF and r["uid"] in scenario]


def summary(rs):
    if not rs:
        return {}
    n = len(rs)
    return dict(n=n, win=sum(int(r["success"]) for r in rs) / n,
                reasons=dict(collections.Counter(r["reason"] for r in rs)),
                path_median=statistics.median(float(scenario[r["uid"]]["path_m"]) for r in rs),
                duration_mean=statistics.mean(float(r["duration_s"]) for r in rs),
                shots_mean=statistics.mean(int(r["shots"]) for r in rs),
                hit_rate=sum(int(r["hits"]) for r in rs) / max(1, sum(int(r["shots"]) for r in rs)),
                return_mean=statistics.mean(float(r["return"]) for r in rs))


recent = episodes[-1500:]
out = dict(cutoff=CUTOFF, run=str(RUN), all=summary(episodes), recent=summary(recent))
out["step_bins"] = {str(lo): summary([r for r in episodes if lo <= int(r["global_step"]) < lo + 500_000])
                    for lo in range(1_700_000, CUTOFF, 500_000)}
out["recent_by_map_opponent"] = {}
for m in ("rolling_woods", "ridgeline", "village", "valley", "boulder_field"):
    for rule in (True, False):
        rs = [r for r in recent if scenario[r["uid"]]["variant"] == m and (not r["opponents"]) == rule]
        out["recent_by_map_opponent"][m + ("/rule" if rule else "/model")] = summary(rs)
out["recent_by_reason"] = {reason: summary([r for r in recent if r["reason"] == reason])
                           for reason in ("elimination", "time_limit")}
out["opponent_versions"] = dict(collections.Counter(r["opponents"] or "scripted" for r in episodes))
out["samples"] = {}
for label, rs in (("first250", episodes[:250]), ("last250", episodes[-250:]), ("last300", episodes[-300:])):
    shots = collections.Counter()
    acts = []
    runs = []
    position_count = 0
    for r in rs:
        e = json.loads(pathlib.Path(r["episode_file"]).read_text(encoding="utf-8"))
        me = e["tanks"][0]["name"]
        for sh in e["shots"]:
            if sh["shooter"] == me:
                shots["hit" if sh["hit"] else sh.get("blocked_by", "missing")] += 1
        raw = base64.b64decode(e["actions_i8_b64"])
        v = struct.unpack(f"{len(raw)}b", raw)
        ac = [v[i:i + 11] for i in range(0, len(v), 11 * len(e["external"]))]
        acts.extend(ac)
        prev, count = 0, 0
        for x in ac:
            sign = 1 if x[0] + x[1] > 25 else (-1 if x[0] + x[1] < -25 else 0)
            if sign == prev:
                count += 1
            else:
                if prev:
                    runs.append(count)
                prev, count = sign, 1
        if prev:
            runs.append(count)
        position_count += int("position" in json.loads(scenario[r["uid"]]["reward_components"]))
    out["samples"][label] = dict(n=len(rs), last_uid=rs[-1]["uid"], shots=dict(shots),
        position_component_episodes=position_count,
        brake_mean=statistics.mean(max(0, a[2]) / 127 for a in acts),
        brake_over_half=sum(a[2] > 63 for a in acts) / len(acts),
        throttle_sign_run_median_s=statistics.median(runs) / 10,
        throttle_sign_run_mean_s=statistics.mean(runs) / 10)
state = json.loads((RUN / "tiger1/curriculum.json").read_text(encoding="utf-8"))
out["promotion_at_saved_state"] = {
    k: dict(n=len(v[-60:]), win=statistics.mean(r["win"] for r in v[-60:]),
            resolved=statistics.mean(r["resolved"] for r in v[-60:]),
            path_median=statistics.median(r["path_m"] for r in v[-60:]))
    for k, v in state["metrics"]["v6_1v1"].items() if v}
out["promotion_state_note"] = "Live saved state read separately; may be later than CSV cutoff."
out["discounts"] = {str(s): 0.995 ** (10 * s) for s in (10, 30, 60, 100, 150)}
dest = ROOT / "v6_plateau_evidence_20261120.json"
dest.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=2))
