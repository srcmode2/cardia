"""Postgres/RLS hard gate (Glen, 2026-12-31): execute the real schema
on embedded Postgres (pgserver), then attack tenant isolation with
direct SQL as the non-superuser app role -- not app endpoints.
Also: pg_dump backup -> restore into a fresh database -> deletion
replay from deletion_log must not resurrect erased patients.
Writes reports/postgres-gate-results.json; exits nonzero on failure.
Real schema only; seed rows are labelled gate fixtures, not evidence
of clinical performance."""
import json, os, subprocess, sys, tempfile
import pgserver, psycopg2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = {"checks": [], "failures": []}

def check(name, ok, detail=""):
    RESULTS["checks"].append({"name": name, "ok": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + (f" -- {detail}" if detail else ""))
    if not ok:
        RESULTS["failures"].append(name)

def conn(uri, tenant=None, role="cardia_app"):
    # autocommit + session-level tenant: with a transaction, a rollback
    # after a denied statement also reverts SET ROLE, and later attacks
    # would silently run as superuser (RLS bypass) -- caught live.
    c = psycopg2.connect(uri); c.autocommit = True
    cur = c.cursor()
    if role: cur.execute(f"SET ROLE {role}")
    if tenant is not None:
        cur.execute("SELECT set_config('app.tenant_id', %s, false)", (tenant,))
    return c

def main():
    pgdata = tempfile.mkdtemp(prefix="cardia-pg-")
    srv = pgserver.get_server(pgdata)
    uri = srv.get_uri()
    schema = open(os.path.join(ROOT, "agent/postgres_schema.sql")).read()
    admin = psycopg2.connect(uri); admin.autocommit = True
    ac = admin.cursor()
    ac.execute(schema); ac.execute(schema)  # idempotent re-apply
    check("schema executes twice (idempotent)", True)
    ac.execute("SELECT version()"); RESULTS["postgres"] = ac.fetchone()[0]
    ac.execute("""SELECT relname FROM pg_class WHERE relrowsecurity
                  AND relforcerowsecurity ORDER BY 1""")
    rls = [r[0] for r in ac.fetchall()]
    RESULTS["rls_forced_tables"] = rls
    expect = {"patients","recordings","tasks","audit","referrals",
              "notifications","jobs","deletion_log","outcomes",
              "outcome_history","waveforms","idempotency",
              "inference_provenance"}
    check("RLS enabled+forced on all 13 tables", expect <= set(rls), ",".join(rls))
    ac.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname='cardia_app'")
    check("cardia_app is non-superuser, no BYPASSRLS", ac.fetchone() == (False, False))

    # Seed two tenants through the app role itself.
    for t in ("clinic-a", "clinic-b"):
        c = conn(uri, t); cur = c.cursor()
        cur.execute("INSERT INTO patients(id,tenant_id,name,age,consent_status)"
                    " VALUES(%s,%s,'Gate Fixture',70,'granted')", (f"p-{t}", t))
        cur.execute("INSERT INTO recordings(id,tenant_id,patient_id,fs,band,state)"
                    " VALUES(%s,%s,%s,300,'held','held')", (f"r-{t}", t, f"p-{t}"))
        cur.execute("INSERT INTO tasks(id,tenant_id,recording_id,patient_id,kind,priority,due)"
                    " VALUES(%s,%s,%s,%s,'clinician_confirm',8,now())",
                    (f"t-{t}", t, f"r-{t}", f"p-{t}"))
        cur.execute("INSERT INTO outcomes VALUES(%s,'afib_confirmed','x',now())", (f"r-{t}",))
        cur.execute("INSERT INTO outcome_history(recording_id,clinician_label,actor)"
                    " VALUES(%s,'afib_confirmed','dr')", (f"r-{t}",))
        cur.execute("INSERT INTO waveforms VALUES(%s,300,'abc',%s)",
                    (f"r-{t}", psycopg2.Binary(b"\x00\x01")))
        cur.execute("INSERT INTO idempotency VALUES(%s,'k1','h',%s)", (f"p-{t}", f"r-{t}"))
        cur.execute("INSERT INTO inference_provenance(recording_id,band) VALUES(%s,'high')", (f"r-{t}",))
        cur.execute("INSERT INTO referrals(id,recording_id,patient_id,tenant_id,destination,state)"
                    " VALUES(%s,%s,%s,%s,'dest','pending')", (f"ref-{t}", f"r-{t}", f"p-{t}", t))
        cur.execute("INSERT INTO notifications(id,patient_id,tenant_id,channel,state)"
                    " VALUES(%s,%s,%s,'sms','queued_no_provider')", (f"n-{t}", f"p-{t}", t))
        cur.execute("INSERT INTO clinician_roster(id,tenant_id,name,channel,escalation_order)"
                    " VALUES(%s,%s,'Dr Seed','sms',1)", (f"roster-{t}", t))
        cur.execute("INSERT INTO jobs(id,kind,state,tenant_id) VALUES(%s,'ingest','pending',%s)",
                    (f"j-{t}", t))
        cur.execute("INSERT INTO audit(tenant_id,actor,action,entity) VALUES(%s,'dr','seed',%s)",
                    (t, f"r-{t}"))
        c.commit(); c.close()
    check("held band accepted; both tenants seeded via app role", True)

    # Direct-SQL attacks as clinic-a against clinic-b, every table.
    tables = {  # table: (id column, clinic-b id value)
        "patients": ("id", "p-clinic-b"), "recordings": ("id", "r-clinic-b"),
        "tasks": ("id", "t-clinic-b"), "referrals": ("id", "ref-clinic-b"),
        "notifications": ("id", "n-clinic-b"), "jobs": ("id", "j-clinic-b"),
        "outcomes": ("recording_id", "r-clinic-b"),
        "outcome_history": ("recording_id", "r-clinic-b"),
        "waveforms": ("recording_id", "r-clinic-b"),
        "idempotency": ("patient_id", "p-clinic-b"),
        "inference_provenance": ("recording_id", "r-clinic-b"),
        "clinician_roster": ("id", "roster-clinic-b"),
    }
    for tbl, (col, bid) in tables.items():
        c = conn(uri, "clinic-a"); cur = c.cursor()
        cur.execute(f"SELECT count(*) FROM {tbl} WHERE {col}=%s", (bid,))
        seen = cur.fetchone()[0]
        try:
            cur.execute(f"UPDATE {tbl} SET {col}={col} WHERE {col}=%s", (bid,))
            upd = cur.rowcount
        except psycopg2.errors.InsufficientPrivilege:
            c.rollback(); upd = 0  # append-only grant: also blocked
            cur = c.cursor()
            cur.execute("SELECT set_config('app.tenant_id','clinic-a',false)")
        try:
            cur.execute(f"DELETE FROM {tbl} WHERE {col}=%s", (bid,))
            dele = cur.rowcount
        except psycopg2.errors.InsufficientPrivilege:
            c.rollback(); dele = 0
        c.rollback(); c.close()
        check(f"cross-tenant {tbl}: select/update/delete blocked",
              seen == 0 and upd == 0 and dele == 0, f"seen={seen} upd={upd} del={dele}")
    # audit: select blocked; update/delete permission-denied (append-only)
    c = conn(uri, "clinic-a"); cur = c.cursor()
    cur.execute("SELECT count(*) FROM audit WHERE tenant_id='clinic-b'")
    check("cross-tenant audit select blocked", cur.fetchone()[0] == 0)
    for sql in ("UPDATE audit SET actor='x'", "DELETE FROM audit",
                "UPDATE outcome_history SET actor='x'", "DELETE FROM outcome_history",
                "DELETE FROM deletion_log"):
        try:
            cur.execute(sql); c.commit(); ok = False
        except psycopg2.errors.InsufficientPrivilege:
            c.rollback(); ok = True
        except Exception:
            c.rollback(); ok = False
        check(f"append-only: {sql.split()[0]} {sql.split()[1]} denied", ok)
    c.close()
    # Insert spoofing: write rows stamped clinic-b, or child of b's recording
    spoofs = [
        ("patients tenant spoof", "INSERT INTO patients(id,tenant_id) VALUES('p-x','clinic-b')"),
        ("recordings tenant spoof", "INSERT INTO recordings(id,tenant_id,patient_id,state) VALUES('r-x','clinic-b','p-clinic-a','held')"),
        ("outcome child of other tenant", "INSERT INTO outcomes VALUES('r-clinic-b','not_afib','x',now())"),
        ("waveform child of other tenant", "INSERT INTO waveforms VALUES('r-clinic-b',300,'x','\\x00')"),
        ("idempotency child of other tenant", "INSERT INTO idempotency VALUES('p-clinic-b','k2','h',NULL)"),
        ("audit tenant spoof", "INSERT INTO audit(tenant_id,actor) VALUES('clinic-b','x')"),
        ("jobs tenant spoof", "INSERT INTO jobs(id,state,tenant_id) VALUES('j-x','pending','clinic-b')"),
    ]
    for name, sql in spoofs:
        c = conn(uri, "clinic-a"); cur = c.cursor()
        try:
            cur.execute(sql); c.commit(); ok = False
        except Exception:
            c.rollback(); ok = True
        c.close(); check(f"insert blocked: {name}", ok)
    # No tenant set at all: fail closed
    c = conn(uri, None); cur = c.cursor()
    cur.execute("SELECT count(*) FROM patients")
    n = cur.fetchone()[0]
    try:
        cur.execute("INSERT INTO patients(id,tenant_id) VALUES('p-y','clinic-a')")
        c.commit(); ins = True
    except Exception:
        c.rollback(); ins = False
    c.close()
    check("no tenant set: zero rows, insert refused", n == 0 and not ins)
    # Own-tenant access still works (RLS is isolation, not lockout)
    c = conn(uri, "clinic-a"); cur = c.cursor()
    cur.execute("SELECT count(*) FROM patients"); own = cur.fetchone()[0]
    c.rollback(); c.close()
    check("own-tenant access works", own == 1)

    # Backup (pg_dump) -> restore into fresh DB -> deletion replay.
    # First erase clinic-a patient in live DB and log it.
    dump = os.path.join(pgdata, "backup.dump")
    bin_dir = os.path.join(os.path.dirname(pgserver.__file__), "pginstall", "bin")
    env = dict(os.environ)
    # dump BEFORE deletion: restore must not resurrect after replay
    r = subprocess.run([os.path.join(bin_dir, "pg_dump"), "-Fc", "-h", pgdata,
                        "-U", "postgres", "-d", "postgres", "-f", dump],
                       capture_output=True, text=True, env=env)
    check("pg_dump backup", r.returncode == 0 and os.path.getsize(dump) > 0,
          r.stderr.strip()[:200])
    c = conn(uri, "clinic-a"); cur = c.cursor()
    try:
        cur.execute("SELECT erase_patient('p-clinic-b','attacker')"); ok = False
    except Exception:
        ok = True
    check("cross-tenant erase_patient refused", ok)
    cur.execute("SELECT erase_patient('p-clinic-a','gate')")
    c.close()
    ac.execute("CREATE DATABASE cardia_restore")
    r = subprocess.run([os.path.join(bin_dir, "pg_restore"), "-h", pgdata,
                        "-U", "postgres", "-d", "cardia_restore", dump],
                       capture_output=True, text=True, env=env)
    check("pg_restore into fresh database", r.returncode == 0, r.stderr.strip()[:200])
    restore_uri = uri.replace("/postgres?", "/cardia_restore?")
    rc = psycopg2.connect(restore_uri); rc.autocommit = True; rcur = rc.cursor()
    rcur.execute("SELECT count(*) FROM patients WHERE id='p-clinic-a'")
    check("pre-deletion backup does contain patient (replay is load-bearing)",
          rcur.fetchone()[0] == 1)
    # Replay deletion_log from live DB onto restored DB
    ac.execute("SELECT patient_id, tenant_id FROM deletion_log")
    for pid, tid in ac.fetchall():
        rcur.execute("SELECT set_config('app.tenant_id', %s, false)", (tid,))
        rcur.execute("SELECT erase_patient(%s,'replay')", (pid,))
    rcur.execute("SELECT name, consent_status FROM patients WHERE id='p-clinic-a'")
    tomb = rcur.fetchone()
    rcur.execute("SELECT count(*) FROM recordings WHERE patient_id='p-clinic-a'")
    recs = rcur.fetchone()[0]
    rcur.execute("SELECT count(*) FROM patients WHERE id='p-clinic-b'")
    other = rcur.fetchone()[0]
    check("deletion replay: erased patient scrubbed, recordings gone, "
          "other tenant intact",
          tomb == ("[deleted]", "withdrawn") and recs == 0 and other == 1,
          f"tombstone={tomb} recordings={recs} other={other}")
    # RLS still enforced on restored DB
    c = conn(restore_uri, "clinic-a"); cur = c.cursor()
    cur.execute("SELECT count(*) FROM patients WHERE id='p-clinic-b'")
    check("RLS enforced after restore", cur.fetchone()[0] == 0)
    c.rollback(); c.close(); rc.close(); admin.close(); srv.cleanup()

    RESULTS["verdict"] = "PASS" if not RESULTS["failures"] else "FAIL"
    out = os.path.join(ROOT, "reports/postgres-gate-results.json")
    json.dump(RESULTS, open(out, "w"), indent=1)
    print(f"{len(RESULTS['checks'])} checks, failures: {RESULTS['failures']}")
    return 0 if not RESULTS["failures"] else 1

if __name__ == "__main__":
    sys.exit(main())
