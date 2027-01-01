"""READ-ONLY schema inspection of the CPSC 2021 subset in Hugging Face dayveedd/ecg-af-250hz.
No model is run and no metrics are computed. Used to write the labelling rule before testing."""
import collections, json, os, sys
import pyarrow.parquet as pq
from huggingface_hub import hf_hub_download
REPO = "dayveedd/ecg-af-250hz"
SUB = "cpsc-2021-paroxysmal-af-event-detection-dataset"
BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
def get(p):
    return hf_hub_download(REPO, p, repo_type="dataset")
meta = [json.loads(l) for l in open(get(f"metadata/{SUB}.jsonl"), encoding="utf-8") if l.strip()]
print("recordings in index:", len(meta))
print("af_present counts:", collections.Counter(m.get("af_present") for m in meta))
print("has_rhythm_annotations:", collections.Counter(m.get("has_rhythm_annotations") for m in meta))
print("num_rhythm_episodes>0:", sum((m.get("num_rhythm_episodes") or 0) > 0 for m in meta))
print("channel_names:", collections.Counter(tuple(m.get("channel_names") or []) for m in meta))
print("original_sampling_rate:", collections.Counter(m.get("original_sampling_rate") for m in meta))
af = [m for m in meta if m.get("af_present")][:2]
nonaf = [m for m in meta if not m.get("af_present")][:1]
for m in af + nonaf:
    print("\n=== record", m["recording_name"], "af_present", m.get("af_present"))
    ann = json.load(open(get(m["annotations_path"]), encoding="utf-8"))
    print("top-level keys:", list(ann))
    print("beat_annotations keys:", list(ann.get("beat_annotations") or {}))
    sym = (ann.get("beat_annotations") or {}).get("symbols") or (ann.get("beat_annotations") or {}).get("labels") or []
    print("beat symbol counts:", collections.Counter(sym).most_common(10))
    print("rhythm_episodes count:", len(ann.get("rhythm_episodes") or []))
    for ep in (ann.get("rhythm_episodes") or [])[:3]:
        print("  episode:", json.dumps(ep)[:300])
    print("labels block:", json.dumps(ann.get("labels"))[:600])
    t = pq.read_table(get(m["parquet_path"]))
    print("parquet columns:", t.column_names[:8], "rows:", t.num_rows)
    md = t.schema.metadata or {}
    for k, v in md.items():
        print("  footer", k.decode(errors="replace"), ":", v.decode(errors="replace")[:400])
os.makedirs(os.path.join(BASE, "reports"), exist_ok=True)
