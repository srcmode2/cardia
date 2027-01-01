"""Pre-registered v5 analysis (cardia/reports/ltafdb-preregistration-v5.md).

LTAFDB (PhysioNet ltafdb/1.0.0): 84 real long-term ambulatory recordings (~24 h).
Patient-level P1/P2 and window-level sensitivity (AF windows) and specificity
(sinus windows), with the locked product at locked thresholds. Descriptive.

Reuses the checksum-verified downloader and scoring helpers from physionet_suite,
so processing is identical to v4.

Run from cardia/:  python validation/ltafdb_suite.py
Outputs: reports/ltafdb-suite.json and reports/ltafdb-suite.md
"""
import json, os, platform, sys, time
from collections import Counter

import numpy as np
import wfdb

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from physionet_suite import (  # noqa: E402
    FS, WIN, SEED, fetch_record, records_of, _sums, af_spans, is_af,
    to_250, wilson, patient_flags, REPORTS)
from agent import core  # noqa: E402

B = 2000


def window_labels(spans, n_native, fs):
    """Label each 30 s window (native-sample indices) AF / SINUS / OTHER."""
    w = 30 * fs
    labels = []
    for k in range(n_native // w):
        a, b = k * w, (k + 1) * w
        lab = "OTHER"
        for s, e, note in spans:
            if s <= a and b <= e:
                if is_af(note):
                    lab = "AF"
                elif note.startswith("(N"):
                    lab = "SINUS"
                break
        labels.append((k, lab))
    return labels


def cluster_ci(per_record, key_hit, key_n, B=B):
    """Record-cluster bootstrap CI for sum(hit)/sum(n)."""
    hits = np.array([r[key_hit] for r in per_record], float)
    ns = np.array([r[key_n] for r in per_record], float)
    if ns.sum() == 0:
        return None
    rng = np.random.default_rng(SEED)
    vals = []
    for _ in range(B):
        idx = rng.integers(0, len(per_record), len(per_record))
        d = ns[idx].sum()
        if d:
            vals.append(hits[idx].sum() / d)
    lo, hi = np.percentile(vals, [2.5, 97.5])
    return [round(float(lo), 4), round(float(hi), 4)]


def main():
    t0 = time.time()
    recs = records_of("ltafdb")
    out = {"protocol": "cardia/reports/ltafdb-preregistration-v5.md", "seed": SEED,
           "bootstrap_B": B, "window_s": 30, "fs_analysis": FS,
           "server_env": {"platform": platform.platform(), "cpus": os.cpu_count(),
                          "python": platform.python_version()}}
    per_record = []
    excluded = {"no_published_checksum_for_dat": []}
    failures = []

    for rec in recs:
        if f"{rec}.dat" not in _sums("ltafdb"):
            excluded["no_published_checksum_for_dat"].append(rec)
            continue
        base = fetch_record("ltafdb", rec)
        sig = wfdb.rdrecord(base, channels=[0])
        ann = wfdb.rdann(base, "atr")
        spans = af_spans(ann, sig.sig_len)
        labels = window_labels(spans, sig.sig_len, sig.fs)
        x = to_250(np.asarray(sig.p_signal[:, 0], dtype=float), sig.fs)
        bands = []
        nonfinite = 0
        for k, lab in labels:
            w = x[k * WIN:(k + 1) * WIN]
            if len(w) < WIN or not np.all(np.isfinite(w)):
                bands.append("nonfinite")
                nonfinite += 1
                continue
            try:
                bands.append(core.analyze(w.tolist(), fs=FS).get("band", "error"))
            except Exception:
                bands.append("error")
                failures.append(rec)
        has_af = any(lab == "AF" for _, lab in labels)
        scored = [(b, lab) for b, (_, lab) in zip(bands, labels) if b != "nonfinite"]
        af_w = [b for b, lab in scored if lab == "AF"]
        sin_w = [b for b, lab in scored if lab == "SINUS"]
        pat = patient_flags([b for b, _ in scored])
        per_record.append({
            "record": rec, "has_af_span": has_af,
            "hours": round(sig.sig_len / sig.fs / 3600, 2),
            "af_n": len(af_w), "af_hit": sum(b == "high" for b in af_w),
            "af_unreadable": sum(b in ("unreadable", "error") for b in af_w),
            "sin_n": len(sin_w), "sin_flag": sum(b == "high" for b in sin_w),
            "sin_unreadable": sum(b in ("unreadable", "error") for b in sin_w),
            "patient": pat, "nonfinite_windows": nonfinite,
            "band_counts_af": dict(Counter(af_w)), "band_counts_sinus": dict(Counter(sin_w)),
        })
        print(f"{rec}: af {len(af_w)} sinus {len(sin_w)} P1 {pat['P1_any_high']}", flush=True)

    if failures:
        raise SystemExit(f"scoring errors in records {sorted(set(failures))}")

    af_pat = [r for r in per_record if r["has_af_span"]]
    neg_pat = [r for r in per_record if not r["has_af_span"]]
    p1_af = sum(r["patient"]["P1_any_high"] for r in af_pat)
    p1_neg = sum(r["patient"]["P1_any_high"] for r in neg_pat)
    p2_rows_af = [r for r in af_pat if r["patient"]["P2_majority_high"] is not None]
    p2_af = sum(r["patient"]["P2_majority_high"] for r in p2_rows_af)

    af_n = sum(r["af_n"] for r in per_record); af_hit = sum(r["af_hit"] for r in per_record)
    sin_n = sum(r["sin_n"] for r in per_record); sin_flag = sum(r["sin_flag"] for r in per_record)
    af_unread = sum(r["af_unreadable"] for r in per_record)
    sin_unread = sum(r["sin_unreadable"] for r in per_record)
    sin_read_n = sin_n - sin_unread
    sin_read_flag = sin_flag

    out["records"] = {"total_listed": len(recs), "analysed": len(per_record),
                      "excluded": excluded, "hours_analysed": round(sum(r["hours"] for r in per_record), 1),
                      "af_patients": len(af_pat), "negative_patients": len(neg_pat)}
    out["patient_level"] = {
        "P1_sensitivity": [p1_af, len(af_pat), p1_af / len(af_pat) if af_pat else None,
                           wilson(p1_af, len(af_pat))],
        "P1_specificity": ([len(neg_pat) - p1_neg, len(neg_pat),
                            (len(neg_pat) - p1_neg) / len(neg_pat),
                            wilson(len(neg_pat) - p1_neg, len(neg_pat))] if neg_pat else "not estimable: no negative patients"),
        "P2_sensitivity": [p2_af, len(p2_rows_af), p2_af / len(p2_rows_af) if p2_rows_af else None,
                           wilson(p2_af, len(p2_rows_af))],
        "P2_note": "P2 sensitivity is over AF patients with at least 10 readable windows",
    }
    out["window_level"] = {
        "AF_windows": af_n, "AF_high": af_hit, "AF_unreadable": af_unread,
        "AF_sensitivity": [af_hit, af_n, af_hit / af_n if af_n else None, wilson(af_hit, af_n)],
        "AF_sensitivity_cluster_bootstrap95": cluster_ci(per_record, "af_hit", "af_n"),
        "sinus_windows": sin_n, "sinus_high": sin_flag, "sinus_unreadable": sin_unread,
        "sinus_specificity_all_windows": [sin_n - sin_flag, sin_n,
                                          (sin_n - sin_flag) / sin_n if sin_n else None,
                                          wilson(sin_n - sin_flag, sin_n)],
        "sinus_specificity_readable_only": [sin_read_n - sin_read_flag, sin_read_n,
                                            (sin_read_n - sin_read_flag) / sin_read_n if sin_read_n else None],
        "sinus_flag_rate_cluster_bootstrap95": cluster_ci(
            [{"f": r["sin_flag"], "n": r["sin_n"]} for r in per_record], "f", "n"),
        "sinus_flags_per_hour": round(sin_flag / (sum(r["sin_n"] for r in per_record) * 30 / 3600), 3) if sin_n else None,
    }
    out["per_record"] = per_record
    out["seconds"] = round(time.time() - t0, 1)

    with open(os.path.join(REPORTS, "ltafdb-suite.json"), "w") as f:
        json.dump(out, f, indent=1)
    with open(os.path.join(REPORTS, "ltafdb-suite.md"), "w") as f:
        f.write(to_md(out))
    print(to_md(out))


def _ci(v):
    return "n/a" if v is None else f"{v[2]:.3f} ({v[3][0]:.3f}–{v[3][1]:.3f})" if len(v) == 4 and v[3] else str(v)


def to_md(o):
    r, p, w = o["records"], o["patient_level"], o["window_level"]
    L = ["# Pre-registered v5: LTAFDB ambulatory long-term analysis\n",
         f"Protocol: `{o['protocol']}`. Locked product at locked thresholds; 30 s windows at 250 Hz; seed {o['seed']}.\n",
         "## Records\n",
         f"- Listed {r['total_listed']}; analysed {r['analysed']}; hours analysed {r['hours_analysed']}",
         f"- AF patients {r['af_patients']}; negative patients {r['negative_patients']}",
         f"- Excluded: {r['excluded']}\n",
         "## Patient level\n",
         f"- P1 sensitivity: {p['P1_sensitivity'][0]}/{p['P1_sensitivity'][1]} = {p['P1_sensitivity'][2]:.3f} (95% CI {p['P1_sensitivity'][3][0]:.3f}–{p['P1_sensitivity'][3][1]:.3f})" if p['P1_sensitivity'][2] is not None else "- P1 sensitivity: n/a",
         f"- P1 specificity: {p['P1_specificity'] if isinstance(p['P1_specificity'], str) else str(p['P1_specificity'][0]) + '/' + str(p['P1_specificity'][1])}",
         f"- P2 sensitivity: {p['P2_sensitivity'][0]}/{p['P2_sensitivity'][1]}" if p['P2_sensitivity'][1] else "- P2 sensitivity: n/a",
         f"- {p['P2_note']}\n",
         "## Window level\n",
         f"- AF windows {w['AF_windows']}; flagged high {w['AF_high']}; unreadable {w['AF_unreadable']}",
         f"- AF window sensitivity {w['AF_sensitivity'][2]:.3f} (Wilson {w['AF_sensitivity'][3][0]:.3f}–{w['AF_sensitivity'][3][1]:.3f}; cluster bootstrap {w['AF_sensitivity_cluster_bootstrap95']})",
         f"- Sinus windows {w['sinus_windows']}; flagged high {w['sinus_high']}; unreadable {w['sinus_unreadable']}",
         f"- Sinus specificity (unreadable counted as not flagged) {w['sinus_specificity_all_windows'][2]:.4f} (Wilson {w['sinus_specificity_all_windows'][3][0]:.4f}–{w['sinus_specificity_all_windows'][3][1]:.4f})",
         f"- Sinus specificity, readable only {w['sinus_specificity_readable_only'][2]:.4f}",
         f"- Sinus high-band windows per hour of sinus rhythm: {w['sinus_flags_per_hour']}",
         "- Descriptive only. No pass threshold. Not clinical validation.\n"]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
