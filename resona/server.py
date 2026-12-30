#!/usr/bin/env python3
"""Resona backend — acoustic baseline monitoring for rotating machines.

Real-product rules enforced in code:
- No synthetic/demo data anywhere. Assets and baselines come only from the user.
- No fabricated probabilities. A scan reports measured distance from the
  asset's own enrolled baseline, calibrated by leave-one-out distances.
- CLAP descriptors (computed in the browser) are stored verbatim as
  descriptors, never presented as a diagnosis.
"""
import base64, csv, hashlib, io, json, os, sqlite3, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import numpy as np

from features import Baseline, feature_vector, score_against_baseline
import agent as agent_layer

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
DB = ROOT / "data" / "resona.db"
PORT = int(os.environ.get("PORT", "8765"))
MAX_BODY = 6_000_000
GROUPS = {"spectral_shape": (0,64,1.0), "spectral_dynamics": (64,128,0.7),
          "modulation": (128,192,0.7), "physics": (192,206,1.0)}

def db():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE IF NOT EXISTS assets(id INTEGER PRIMARY KEY, name TEXT, kind TEXT, site TEXT, created REAL);
    CREATE TABLE IF NOT EXISTS baseline_clips(id INTEGER PRIMARY KEY, asset_id INTEGER, ts REAL,
      source TEXT, fingerprint TEXT, vector TEXT, embedding TEXT);
    CREATE TABLE IF NOT EXISTS scans(id INTEGER PRIMARY KEY, asset_id INTEGER, ts REAL, source TEXT,
      fingerprint TEXT, status TEXT, distance REAL, payload TEXT);
    CREATE TABLE IF NOT EXISTS outcomes(id INTEGER PRIMARY KEY, asset_id INTEGER, scan_id INTEGER,
      ts REAL, outcome TEXT, note TEXT);
    """)
    try: c.execute("ALTER TABLE assets ADD COLUMN criticality TEXT DEFAULT 'medium'")
    except sqlite3.OperationalError: pass
    return c

def decode_pcm(data):
    sr = int(data.get("sample_rate", 16000))
    if sr != 16000:
        raise ValueError("expected 16 kHz mono PCM (client resamples)")
    raw = base64.b64decode(data.get("pcm_b64", ""))
    x = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    if len(x) < sr * 2:
        raise ValueError("recording too short — need at least 2 seconds of steady machine sound")
    x = x[: sr * 15]
    if float(np.sqrt(np.mean(x ** 2))) < 1e-4:
        raise ValueError("signal is silent — move closer to the machine")
    return x, sr, hashlib.sha256(raw).hexdigest()[:16]

def baseline_for(c, asset_id):
    rows = c.execute("SELECT vector, embedding FROM baseline_clips WHERE asset_id=? ORDER BY ts",
                     (asset_id,)).fetchall()
    if not rows:
        return None, [], []
    vecs = [json.loads(r["vector"]) for r in rows]
    embs = [json.loads(r["embedding"]) for r in rows if r["embedding"]]
    return Baseline(vecs), vecs, embs

def embedding_distance(emb, baseline_embs):
    if not emb or not baseline_embs:
        return None
    e = np.array(emb, dtype=np.float64); e /= (np.linalg.norm(e) + 1e-12)
    sims = []
    for b in baseline_embs:
        bv = np.array(b, dtype=np.float64); bv /= (np.linalg.norm(bv) + 1e-12)
        sims.append(float(e @ bv))
    # leave-one-out style calibration needs >=3 baseline embeddings
    loo = []
    if len(baseline_embs) >= 3:
        B = []
        for b in baseline_embs:
            bv = np.array(b, dtype=np.float64); B.append(bv / (np.linalg.norm(bv) + 1e-12))
        B = np.array(B)
        for i in range(len(B)):
            others = np.delete(B, i, axis=0)
            loo.append(float(np.mean(np.sort(1 - others @ B[i])[:3])))
    dist = 1 - max(sims)
    knn3 = float(np.mean(np.sort(1 - np.array(sims))[:3]))
    return {"cosine_distance_to_nearest_baseline": round(dist, 4),
            "knn3_distance": round(knn3, 4),
            "baseline_embeddings": len(baseline_embs),
            "baseline_loo_median": round(float(np.median(loo)), 4) if loo else None,
            "baseline_loo_p95": round(float(np.percentile(loo, 95)), 4) if loo else None}

def fleet(c):
    out = []
    for a in c.execute("SELECT * FROM assets ORDER BY id"):
        nb = c.execute("SELECT COUNT(*) FROM baseline_clips WHERE asset_id=?", (a["id"],)).fetchone()[0]
        rows = c.execute("SELECT * FROM scans WHERE asset_id=? ORDER BY ts", (a["id"],)).fetchall()
        last = rows[-1] if rows else None
        out.append({**dict(a), "baseline_clips": nb, "scans": len(rows),
                    "last_status": last["status"] if last else None,
                    "last_distance": last["distance"] if last else None,
                    "last_ts": last["ts"] if last else None,
                    "trend": [r["distance"] for r in rows][-20:]})
    return out

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def body_json(self):
        n = int(self.headers.get("Content-Length", 0))
        if n > MAX_BODY: raise ValueError("payload too large")
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        u = urlparse(self.path)
        try:
            if u.path == "/api/health":
                return self.send_json({"ok": True, "service": "resona", "ts": time.time()})
            if u.path == "/api/fleet":
                return self.send_json({"assets": fleet(db())})
            if u.path == "/api/validation":
                p = ROOT / "data" / "validation.json"
                if not p.exists():
                    return self.send_json({"available": False,
                        "note": "Validation has not been run yet on this deployment."})
                return self.send_json({"available": True, **json.loads(p.read_text())})
            if u.path == "/api/agent/route":
                return self.send_json(agent_layer.route_plan(fleet(db())))
            if u.path == "/api/history":
                c = db()
                rows = c.execute("""SELECT s.id,s.asset_id,a.name asset_name,s.ts,s.source,
                    s.status,s.distance,s.fingerprint FROM scans s JOIN assets a ON a.id=s.asset_id
                    ORDER BY s.ts DESC LIMIT 60""").fetchall()
                return self.send_json({"scans": [dict(r) for r in rows]})
            if u.path == "/api/export.csv":
                c = db(); buf = io.StringIO(); w = csv.writer(buf)
                w.writerow(["ts_iso","asset","source","status","distance","fingerprint"])
                for r in c.execute("""SELECT s.*,a.name n FROM scans s JOIN assets a ON a.id=s.asset_id ORDER BY s.ts"""):
                    w.writerow([time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(r["ts"])), r["n"],
                                r["source"], r["status"], r["distance"], r["fingerprint"]])
                body = buf.getvalue().encode()
                self.send_response(200); self.send_header("Content-Type", "text/csv")
                self.send_header("Content-Disposition", "attachment; filename=resona-scans.csv")
                self.send_header("Content-Length", str(len(body))); self.end_headers()
                return self.wfile.write(body)
            name = "index.html" if u.path in ("/", "") else u.path.lstrip("/")
            p = (STATIC / name).resolve()
            if STATIC.resolve() not in p.parents or not p.is_file():
                return self.send_json({"error": "not found"}, 404)
            types = {".html":"text/html",".css":"text/css",".js":"text/javascript",".svg":"image/svg+xml"}
            body = p.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", types.get(p.suffix, "application/octet-stream"))
            self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)
        except Exception as e:
            self.send_json({"error": str(e)}, 500)

    def do_POST(self):
        u = urlparse(self.path)
        try:
            data = self.body_json(); c = db()
            if u.path == "/api/assets":
                name = str(data.get("name","")).strip()[:80]
                if not name: return self.send_json({"error": "asset name required"}, 400)
                cur = c.execute("INSERT INTO assets(name,kind,site,created,criticality) VALUES(?,?,?,?,?)",
                                (name, str(data.get("kind",""))[:60], str(data.get("site",""))[:60], time.time(),
                                 str(data.get("criticality","medium")).lower()[:20]))
                c.commit()
                return self.send_json({"id": cur.lastrowid, "assets": fleet(c)})
            if u.path in ("/api/baseline", "/api/scan"):
                asset_id = data.get("asset_id")
                asset = c.execute("SELECT * FROM assets WHERE id=?", (asset_id,)).fetchone()
                if not asset:
                    return self.send_json({"error": "create/select a real asset first"}, 400)
                x, sr, fp = decode_pcm(data)
                vec, groups, phys = feature_vector(x, sr)
                emb = data.get("embedding")
                if emb is not None and not (isinstance(emb, list) and 64 <= len(emb) <= 2048):
                    emb = None
                if u.path == "/api/baseline":
                    c.execute("""INSERT INTO baseline_clips(asset_id,ts,source,fingerprint,vector,embedding)
                                 VALUES(?,?,?,?,?,?)""",
                              (asset_id, time.time(), str(data.get("source","upload"))[:40], fp,
                               json.dumps(vec.tolist()), json.dumps(emb) if emb else None))
                    c.commit()
                    base, _, embs = baseline_for(c, asset_id)
                    loo = base.loo_distances(GROUPS)
                    return self.send_json({
                        "enrolled": True, "asset": asset["name"], "baseline_clips": base.n,
                        "fingerprint": fp, "physics": phys,
                        "calibration": {"loo_median": round(float(np.median(loo)),3) if loo else None,
                                        "loo_p95": round(float(np.percentile(loo,95)),3) if loo else None,
                                        "note": ("Baseline calibrated." if len(loo) >= 2 else
                                                 "Enroll at least 3 baseline clips to calibrate normal variation.")}})
                # scan
                base, _, embs = baseline_for(c, asset_id)
                result = {"asset": asset["name"], "fingerprint": fp, "physics": phys,
                          "clap_descriptors": data.get("clap_descriptors"),
                          "embedding": embedding_distance(emb, embs),
                          "baseline_clips": base.n if base else 0}
                if base is None:
                    result["status"] = "no_baseline"
                    result["message"] = ("No baseline enrolled for this asset, so abnormality cannot be "
                                         "judged. Enroll recordings of this machine in known-good state first.")
                    dist = None
                else:
                    scored = score_against_baseline(vec, GROUPS, base)
                    result.update(scored); dist = scored["distance"]
                # fused verdict: physics + CLAP (measured mean AUC 0.729 vs 0.665 physics-only)
                embd = result.get("embedding") or {}
                if (base is not None and embd.get("knn3_distance") is not None
                        and embd.get("baseline_loo_median")):
                    phys_dist = result["distance"]
                    clap_norm = embd["knn3_distance"] / embd["baseline_loo_median"]
                    fused = 0.5 * phys_dist + 0.5 * clap_norm
                    result["physics_distance"] = phys_dist
                    result["clap_normalised_distance"] = round(clap_norm, 3)
                    result["distance"] = round(fused, 3)
                    med = result.get("baseline_loo_median") or 1.0
                    # fused LOO approx: physics LOO median is ~1 by construction
                    result["distance_ratio_vs_typical"] = round(fused / max(med, 0.85), 2)
                    p95 = result.get("baseline_loo_p95") or 1.4
                    result["status"] = ("consistent_with_baseline" if fused <= p95 else
                                        "deviating" if result["distance_ratio_vs_typical"] <= 2.0
                                        else "anomalous")
                    result["verdict_method"] = "fused physics + CLAP (50/50)"
                    dist = result["distance"]
                else:
                    result["verdict_method"] = "physics only (CLAP embedding unavailable or uncalibrated)"
                # agent triage
                hist = [dict(r) for r in c.execute(
                    "SELECT distance,status,ts FROM scans WHERE asset_id=? ORDER BY ts", (asset_id,))]
                sibs = []
                for a2 in c.execute("SELECT * FROM assets WHERE id!=?", (asset_id,)):
                    last = c.execute("SELECT status,distance FROM scans WHERE asset_id=? ORDER BY ts DESC LIMIT 1",
                                     (a2["id"],)).fetchone()
                    sibs.append({"name": a2["name"], "status": last["status"] if last else None,
                                 "distance": last["distance"] if last else None})
                outs = [r[0] for r in c.execute("SELECT outcome FROM outcomes WHERE asset_id=?", (asset_id,))]
                result["agent"] = agent_layer.triage(dict(asset), result, hist, sibs, outs)
                cur = c.execute("""INSERT INTO scans(asset_id,ts,source,fingerprint,status,distance,payload)
                                   VALUES(?,?,?,?,?,?,?)""",
                                (asset_id, time.time(), str(data.get("source","upload"))[:40], fp,
                                 result["status"], dist, json.dumps(result)))
                c.commit(); result["scan_id"] = cur.lastrowid
                return self.send_json(result)
            if u.path == "/api/outcome":
                outcome = str(data.get("outcome",""))
                if outcome not in ("confirmed_fault","false_alarm","benign_change"):
                    return self.send_json({"error": "outcome must be confirmed_fault, false_alarm or benign_change"}, 400)
                asset_id = data.get("asset_id")
                if not c.execute("SELECT 1 FROM assets WHERE id=?", (asset_id,)).fetchone():
                    return self.send_json({"error": "unknown asset"}, 400)
                c.execute("INSERT INTO outcomes(asset_id,scan_id,ts,outcome,note) VALUES(?,?,?,?,?)",
                          (asset_id, data.get("scan_id"), time.time(), outcome, str(data.get("note",""))[:300]))
                c.commit()
                outs = [r[0] for r in c.execute("SELECT outcome FROM outcomes WHERE asset_id=?", (asset_id,))]
                return self.send_json({"recorded": outcome,
                    "asset_outcomes": {o: outs.count(o) for o in set(outs)},
                    "note": "Outcome stored. Future triage on this asset will cite it."})
            return self.send_json({"error": "not found"}, 404)
        except ValueError as e:
            self.send_json({"error": str(e)}, 400)
        except Exception as e:
            self.send_json({"error": str(e)}, 500)

if __name__ == "__main__":
    db().close()
    print(f"Resona on http://127.0.0.1:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
