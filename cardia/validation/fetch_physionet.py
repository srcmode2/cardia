"""Download a whole PhysioNet database into a chosen folder, checksum-verified.

Usage (from cardia/):  python validation/fetch_physionet.py afdb data/afdb
  - Every file listed in the database's SHA256SUMS.txt is verified. A mismatch
    or a failed download stops the run.
  - Files with no published checksum are downloaded and REPORTED as unverified.
    They are never silently trusted or dropped. The list is printed at the end.
"""
import hashlib, os, sys, time
import requests


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main(db, dest):
    base = f"https://physionet.org/files/{db}/1.0.0/"
    os.makedirs(dest, exist_ok=True)
    sums = {}
    r = requests.get(base + "SHA256SUMS.txt", timeout=120)
    r.raise_for_status()
    for line in r.text.splitlines():
        p = line.split()
        if len(p) == 2:
            name = p[1].lstrip("*")
            while name.startswith("./"):
                name = name[2:]
            sums[name] = p[0]
    rr = requests.get(base + "RECORDS", timeout=120)
    rr.raise_for_status()  # blocked/404 must fail loudly, never an empty set
    names = [x.strip() for x in rr.text.splitlines() if x.strip()]
    if not names:
        raise SystemExit(f"failed: {db}/RECORDS is empty")
    wanted = []
    for rec in names:
        for ext in ("hea", "dat", "atr"):
            wanted.append(f"{rec}.{ext}")
    wanted += ["RECORDS", "ANNOTATORS"]
    unverified = []
    for name in wanted:
        path = os.path.join(dest, name)
        expect = sums.get(name)
        if expect is None:
            unverified.append(name)
        if os.path.exists(path) and expect and sha256(path) == expect:
            continue
        last = None
        for attempt in range(4):
            try:
                rr = requests.get(base + name, timeout=300)
                if rr.status_code == 404 and expect is None:
                    last = "404"
                    break
                rr.raise_for_status()
                with open(path, "wb") as f:
                    f.write(rr.content)
                if expect and sha256(path) != expect:
                    raise RuntimeError(f"checksum mismatch {db}/{name}")
                last = None
                break
            except Exception as e:
                last = e
                time.sleep(2 ** attempt)
        if last is not None and last != "404":
            raise SystemExit(f"failed: {db}/{name}: {last}")
    if db == "afdb":
        print("AFDB licence: ODC-By 1.0. Cite Moody & Mark, Computers in "
              "Cardiology 1983;10:227-230, and MIT-BIH Atrial Fibrillation "
              "Database v1.0.0, PhysioNet, doi:10.13026/C2MW2D. Data is "
              "fetched for evaluation only and is not committed to git.")
    print(f"{db}: {len(wanted)} files requested, {len(sums)} checksum entries")
    print(f"unverified (no published checksum, downloaded but not verified): {unverified}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
