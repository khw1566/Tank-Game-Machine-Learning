"""모델 품질표: 단계 진입 시점 기준 행 정렬 패치. 사용: python patch_quality.py <training/python 폴더>"""
import sys
from pathlib import Path

root = Path(sys.argv[1])


def patch(path, pairs):
    raw = path.read_bytes().decode("utf-8")
    for old, new in pairs:
        old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
        if raw.count(old) != 1:
            raise SystemExit(f"{path.name}: 대상 문자열 {raw.count(old)}회 발견 → 중단\n{old[:120]}")
        raw = raw.replace(old, new)
    path.write_bytes(raw.encode("utf-8"))
    print("patched", path)


PY_PAIRS = [
    ("""        bucket, grid, recent = self.map_history(records, window=40)
""", """        log = read_jsonl(self.run_dir / "curriculum_log.jsonl")
        bucket, grid, recent, rgrid, starts = self.map_history(records, window=40, log=log)
"""),
    ("""        return {"bucket": bucket, "grid": grid, "recent": recent,
                "stages": stages, "models": models, "branch": branch, "tanks": curriculum_v4.SHARED_TANKS}
""", """        return {"bucket": bucket, "grid": grid, "recent": recent, "rgrid": rgrid, "starts": starts,
                "stages": stages, "models": models, "branch": branch, "tanks": curriculum_v4.SHARED_TANKS}
"""),
    ("""        bucket, grid, _ = self.map_history(records)
""", """        log = read_jsonl(self.run_dir / "curriculum_log.jsonl")
        bucket, grid, _, rgrid, starts = self.map_history(records, log=log)
"""),
    ("""        return {"bucket": bucket, "grid": grid, "recent": recent, "stages": stages,
""", """        return {"bucket": bucket, "grid": grid, "recent": recent, "rgrid": rgrid, "starts": starts, "stages": stages,
"""),
    ("""    @staticmethod
    def map_history(records, window=0):
        top = max((float(row.get("global_step") or 0) for row, _ in records), default=0)
        bucket = max(50_000, int(round(top / 30 / 50_000)) * 50_000)
        grid, recent = {}, {}
        for r, ident in records:
            tank = r.get("tank", "")
            parts = r.get("learner_policy", "").split("/")
            model = parts[1] if len(parts) > 2 else tank
            b = int(float(r.get("global_step") or 0) // bucket)
            ok = int(str(r.get("success")) in ("1", "1.0", "True"))
            key = f"{ident}@{tank}"
            cell = grid.setdefault(model, {}).setdefault(str(b), {}).setdefault(key, [0, 0, 0.0])
            cell[0] += 1
            cell[1] += ok
            cell[2] += float(r.get("return") or 0)
            if window:
                q = recent.setdefault(key, collections.deque(maxlen=window))
                q.append(ok)
        return bucket, grid, {k: [sum(v), len(v)] for k, v in recent.items()}
""", """    @staticmethod
    def map_history(records, window=0, log=None):
        \"\"\"grid = 전체 누적 스텝 구간별, rgrid = 단계 진입 시점(starts)부터 센 상대 스텝 구간별.
        rgrid 칸 = [판수, 성공, 보상 합, 그중 복습 판수]. 복습 판 = 그 모델이 다음 단계에 들어간 뒤 이 단계를 다시 푼 판.\"\"\"
        top = max((float(row.get("global_step") or 0) for row, _ in records), default=0)
        bucket = max(50_000, int(round(top / 30 / 50_000)) * 50_000)

        def model_of(r):
            parts = r.get("learner_policy", "").split("/")
            return parts[1] if len(parts) > 2 else r.get("tank", "")

        # 단계 진입 스텝: 커리큘럼 기록의 첫 진입과 그 단계 첫 판 중 이른 쪽
        starts = {}
        for p in log or []:
            to, m = p.get("to"), p.get("tank")
            if to and m and p.get("from") != to and (m, to) not in starts:
                starts[(m, to)] = float(p.get("global_step") or 0)
        for r, ident in records:
            k = (model_of(r), ident.split(":", 1)[0])
            step = float(r.get("global_step") or 0)
            starts[k] = min(starts.get(k, step), step)
        later = {}
        for (m, _), s in starts.items():
            later.setdefault(m, []).append(s)
        grid, rgrid, recent = {}, {}, {}
        for r, ident in records:
            tank = r.get("tank", "")
            model = model_of(r)
            sid = ident.split(":", 1)[0]
            step = float(r.get("global_step") or 0)
            b = int(step // bucket)
            ok = int(str(r.get("success")) in ("1", "1.0", "True"))
            ret = float(r.get("return") or 0)
            key = f"{ident}@{tank}"
            cell = grid.setdefault(model, {}).setdefault(str(b), {}).setdefault(key, [0, 0, 0.0])
            cell[0] += 1
            cell[1] += ok
            cell[2] += ret
            s0 = starts[(model, sid)]
            rb = max(0, int((step - s0) // bucket))
            review = any(s0 < s <= step for s in later.get(model, ()))
            rc = rgrid.setdefault(model, {}).setdefault(str(rb), {}).setdefault(key, [0, 0, 0.0, 0])
            rc[0] += 1
            rc[1] += ok
            rc[2] += ret
            rc[3] += int(review)
            if window:
                q = recent.setdefault(key, collections.deque(maxlen=window))
                q.append(ok)
        start_map = {}
        for (m, sid), s in starts.items():
            start_map.setdefault(m, {})[sid] = s
        return bucket, grid, {k: [sum(v), len(v)] for k, v in recent.items()}, rgrid, start_map
"""),
]

HTML_PAIRS = [
    ("""      <span class="sub">값</span><select id="v4Metric">""",
     """      <span class="sub">행</span><select id="v4Rows"><option value="rel">단계 진입 후 스텝</option><option value="abs">전체 누적 스텝</option></select>
      <span class="sub">값</span><select id="v4Metric">"""),
    ("""    <p class="hint">행 = 모델(공통 / 전차별) × 스텝 구간, 열 = 단계 · 변형. 학습 판과 복습 판(이전 단계를 가끔 다시 푸는 판)을 함께 집계하므로, 단계를 바꾼 뒤 이전 단계 실력이 유지되는지(망각 여부)가 같은 열에서 보입니다. 행 머리의 표시: <b style="color:var(--muted)">▶ 단계 변경</b> · <b style="color:#9333ea">⑂ 전차별 분기</b>.</p>""",
     """    <p class="hint" id="v4QualityHint"></p>"""),
    ("""  const tf = tsel.value, metric = $("v4Metric").value, bucket = v.bucket;""",
     """  const tf = tsel.value, metric = $("v4Metric").value, bucket = v.bucket;
  const rel = $("v4Rows").value === "rel" && v.rgrid, grid = rel ? v.rgrid : v.grid, starts = v.starts || {};
  $("v4QualityHint").innerHTML = rel
    ? `행 = 모델(공통 / 전차별) × <b>그 단계에 들어간 뒤의 스텝 구간</b>, 열 = 단계 · 변형. 단계마다 진입 시점이 0 이라 새 단계 열은 항상 첫 행부터 채워집니다(열 제목에 진입 스텝 표시). 다음 단계로 넘어간 뒤 이전 단계를 가끔 다시 푼 <b>복습 판</b>은 그 단계 열의 아래쪽에 이어서 쌓이고, 복습 판이 대부분인 칸은 <span style="outline:2px dashed var(--muted);outline-offset:-3px;padding:0 4px">점선 테두리</span>로 구분합니다(망각 여부 확인용). 같은 시점끼리 비교하려면 행을 '전체 누적 스텝'으로 바꾸세요.`
    : `행 = 모델(공통 / 전차별) × 전체 누적 스텝 구간, 열 = 단계 · 변형. 학습 판과 복습 판(이전 단계를 가끔 다시 푸는 판)을 함께 집계하므로, 단계를 바꾼 뒤 이전 단계 실력이 유지되는지(망각 여부)가 같은 행에서 보입니다. 행 머리의 표시: <b style="color:var(--muted)">▶ 단계 변경</b> · <b style="color:#9333ea">⑂ 전차별 분기</b>.`;"""),
    ("""  let html = `<tr><th class="rh">모델 · 스텝</th>${v.stages.map(s => `<th colspan="${s.variants.length}" style="border-bottom:3px solid ${s.color}" data-stage="${s.id}">${esc(STAGE_LABEL[s.id] || s.id).replace("v4 ", "")}</th>`).join("")}</tr>` +""",
     """  const startOf = sid => { const ms = Object.entries(starts).filter(([m, x]) => x[sid] != null && (!tf || m === tf || m === "shared")); return ms.length ? ms.map(([m, x]) => (ms.length > 1 ? (MODEL_LABEL[m] || m) + " " : "") + sf(x[sid])).join(" · ") : ""; };
  let html = `<tr><th class="rh">${rel ? "모델 · 단계 진입 후" : "모델 · 스텝"}</th>${v.stages.map(s => { const st = rel ? startOf(s.id) : ""; return `<th colspan="${s.variants.length}" style="border-bottom:3px solid ${s.color}" data-stage="${s.id}">${esc(STAGE_LABEL[s.id] || s.id).replace("v4 ", "")}${st ? ` <span class="muted" style="font-weight:normal">(진입 ${esc(st)})</span>` : ""}</th>`; }).join("")}</tr>` +"""),
    ("""  const order = ["shared", ...tanks].filter(m => v.grid[m]);
  for (const m of order) {
    const buckets = Object.keys(v.grid[m]).map(Number).sort((a, b) => a - b);
    for (const b of buckets) {
      const lo = b * bucket, hi = lo + bucket;
      const ev = events.filter(p => p.global_step >= lo && p.global_step < hi && (p.tank === m || (m === "shared" && p.tank === "shared")));""",
     """  const order = ["shared", ...tanks].filter(m => grid[m]);
  for (const m of order) {
    const buckets = Object.keys(grid[m]).map(Number).sort((a, b) => a - b);
    for (const b of buckets) {
      const lo = b * bucket, hi = lo + bucket;
      const ev = rel ? [] : events.filter(p => p.global_step >= lo && p.global_step < hi && (p.tank === m || (m === "shared" && p.tank === "shared")));"""),
    ("""      const row = v.grid[m][b];
      html += `<tr class="${br ? "br" : ev.length ? "chg" : ""}"><th class="rh"><span style="color:${MODEL_COLOR[m]}">${MODEL_LABEL[m] || m}</span> ${sf(lo)}–${sf(hi)} <span class="muted">${esc(mark)}</span></th>` + cols.map(c => {
        let n = 0, k = 0, r = 0;
        for (const t of tanks) { if (tf && t !== tf) continue; const x = row[`${c.key}@${t}`]; if (x) { n += x[0]; k += x[1]; r += x[2]; } }
        if (!n) return "<td></td>";
        const rate = k / n, txt = metric === "succ" ? Math.round(rate * 100) : metric === "ret" ? (r / n).toFixed(1) : n;
        return `<td style="${heat(rate, c.s.threshold)}" title="${MODEL_LABEL[m]} ${sf(lo)}–${sf(hi)} · ${esc(c.s.label)} · ${esc(c.vr)}${tf ? " · " + TANK_LABEL[tf] : ""}: ${k}/${n}판 성공 · 평균 보상 ${(r / n).toFixed(2)}">${txt}</td>`;""",
     """      const row = grid[m][b];
      html += `<tr class="${br ? "br" : ev.length ? "chg" : ""}"><th class="rh"><span style="color:${MODEL_COLOR[m]}">${MODEL_LABEL[m] || m}</span> ${rel ? "+" : ""}${sf(lo)}–${rel ? "+" : ""}${sf(hi)} <span class="muted">${esc(mark)}</span></th>` + cols.map(c => {
        let n = 0, k = 0, r = 0, rv = 0;
        for (const t of tanks) { if (tf && t !== tf) continue; const x = row[`${c.key}@${t}`]; if (x) { n += x[0]; k += x[1]; r += x[2]; rv += x[3] || 0; } }
        if (!n) return "<td></td>";
        const rate = k / n, txt = metric === "succ" ? Math.round(rate * 100) : metric === "ret" ? (r / n).toFixed(1) : n;
        const s0 = rel ? starts[m]?.[c.s.id] : null, span = s0 != null ? `진입 후 +${sf(lo)}–+${sf(hi)} (전체 ${sf(s0 + lo)}–${sf(s0 + hi)})` : `${sf(lo)}–${sf(hi)}`;
        const reviewMost = rel && rv * 2 > n;
        return `<td style="${heat(rate, c.s.threshold)}${reviewMost ? ";outline:2px dashed rgba(255,255,255,.55);outline-offset:-3px" : ""}" title="${MODEL_LABEL[m]} ${span} · ${esc(c.s.label)} · ${esc(c.vr)}${tf ? " · " + TANK_LABEL[tf] : ""}: ${k}/${n}판 성공${rv ? ` (복습 판 ${rv})` : ""} · 평균 보상 ${(r / n).toFixed(2)}">${txt}</td>`;"""),
    ("""  ["v4Tank", "v4Metric"].forEach(id => $(id).onchange = renderCurriculumMap);""",
     """  ["v4Tank", "v4Metric", "v4Rows"].forEach(id => $(id).onchange = renderCurriculumMap);"""),
]

patch(root / "dashboard.py", PY_PAIRS)
patch(root / "tankrl" / "dashboard.html", HTML_PAIRS)
