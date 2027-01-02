# Real process-kill crash recovery (real CinC 2017 records)

Worker killed with SIGKILL during real ingests; recovery after the real 900s stale-claim window.

```json
{
  "run": "f6656a",
  "data": "CinC 2017 public records, first 400 (sorted), real ingest and analysis",
  "jobs": 400,
  "real_SIGKILL_trials": 300,
  "trials_exited_before_kill": 0,
  "interrupted_jobs": 273,
  "interrupted_by_stage_at_death": {
    "ingesting": 267,
    "ingested": 4,
    "null": 2
  },
  "checkpoint_victims": 4,
  "checkpoint_victims_resumed": 4,
  "done_before_recovery_wait": 62,
  "stale_window_seconds_real": 900,
  "waited_seconds": 905.0,
  "jobs_run_in_recovery": 338,
  "final_job_states": {
    "done": 400
  },
  "patients_with_duplicate_recordings": [],
  "all_patients_exactly_one_recording": true,
  "victims": [
    {
      "job_id": "186949978673",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "08153084d66f",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "96ce06915e56",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "6160d8f9fc74",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "709b2bb39c70",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "0864f7261739",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "a3af18cdd093",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "cd7a51f9549d",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "4206c94e319e",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "fa67fd259e98",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "1235c13686c0",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "aa631c1b1664",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "1d7b6a5e948a",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "2648ff10ae28",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "630699217350",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "f59db84455cf",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "a6b376250c77",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "888f3ef6bedd",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "008e4ac1eb41",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "2572a650502a",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "6851e9dded7a",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "cccf2fa65093",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "5555d6387715",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "c76f43a5a09c",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "348800fcb7b6",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "74443c42636a",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "cffcab7937af",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "5daf773fb001",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "827ddc7bda45",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "744101ef10e7",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "772f21fe246b",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "fa62ab0f6013",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "882a00039fbd",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "2c26e05ab7b1",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "46ef4cd34929",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "3db2f69aad27",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "53cf028b0253",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "cb6ec48357cb",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "0016c07f6921",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "37fcfe3cffa1",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "0aa65b39b420",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "4b04f0f90a0e",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "ced845f6505b",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "b16703ffc774",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "8a526ecc5fa4",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "6476f90fcc65",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "67462dcf86db",
      "stage_at_death": "ingested",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": true
    },
    {
      "job_id": "a437927f8dac",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "6009744c83d1",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "25517e1f86b4",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "fa2e0cd2276b",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "d38a7b87cfca",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "1d8bd99c8c1a",
      "stage_at_death": null,
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "3e929a439074",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "7ba1241a7b69",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "23dd0081ae0b",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "d1207405a59e",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "bbe2d0065245",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "a3c0a0caf4aa",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "0a633f1b4c52",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "f69d46cf3309",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "7b9cb02a596f",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "e90ffaaa3ed8",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "734342ba2164",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "93e9c796a697",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "3fb5dc7d3ccc",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "641d8922667e",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "c7192f5cfdc7",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "39cadaf08ceb",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "f6e17226feac",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "08603d77b58f",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "8d7fbd55212f",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "9ebbc11a0722",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "c315645f7a74",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "2ee08d85bb33",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "b291ba153060",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "0040d59acd53",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "208234fd2161",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "25a608e07218",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "37501505d786",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "bdd9eca25697",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "bdae430d5a76",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "70dcd6ede0c5",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "f87dc1e8513b",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "0771dd049999",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "41c3f7dc3f3b",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "ada9ced6cdab",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "d9a2b80d281d",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "fbdd036fa873",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "1ce54eac3719",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "0e4a1003a912",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "352c0f2b6b22",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "129d476ceb1f",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "980a9fc9d9b4",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "873f9fa929dd",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "107a28644dba",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "9c2a0fcefce7",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "88d7b043af70",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "15aeba837fc9",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "6059dd9c142e",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "21d405a11db3",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "1e2b5c10f423",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "e382e1820890",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "417208566cf0",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "5fa1d6476783",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "7614061fbf44",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "cc1f1ba5d4b6",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "e94da1c82777",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "1d388a5c23e9",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "0f0ebd468029",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "9ecde648808e",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "5437868a5bf2",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "9fd66761c228",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "43a0be6384e6",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "7fd016039e3e",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "0dcf5e671781",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "a84293d3607f",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "704fcbc74fd7",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "b455e77c5c2d",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "418ca12f0d21",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "37fd9150bb39",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "b6960af03224",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "453f7c41cc6a",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "acd36f86b14a",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "e2f1e7e0e0bb",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "707e11778d4d",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "83588a73b4eb",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "08e0510fda86",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "61c260e42e2f",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "1d21785deab3",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "cac9e0d2b490",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "ba73fb8886b4",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "820bef0faabc",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "7c924aa6609d",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "e1f57fb827b7",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "dfa8928d6083",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "ce8195000614",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "6f9fe1fc6522",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "3a1a9b6e5641",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "cc2ef09b8100",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "34cba8b861ac",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "7df06a647bc3",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "b6175d4e1ae5",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "37f82398c7ad",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "3ecabe9cffd8",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "9bfe5998703e",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "34d90b70f9cb",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "1de6bff46450",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "49dca14f259a",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "b60b792a7606",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "e64a82c5fd69",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "bce146cb95bb",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "c73640bb97a0",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "b7852eadb663",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "da9e0ea1afc0",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "96e667a36748",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "4047124a18e9",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "3fd0ea8bede3",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "b360193c1c63",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "2bc470f6a5c6",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "5ca4f36afc91",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "c2cdbd5e691b",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "eea2ad6bc504",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "1743da3c4ce3",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "f9ad63ecee32",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "c776bccb451b",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "97aa8c749172",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "8bde5c5f93ed",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "7df71a98a33c",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "66a72d9788d3",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "46bd6d0fa288",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "36e158a42080",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "14acd9ad3ed8",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "bca9d9dc54b1",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "fbaa500d2b34",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "1dabb947001b",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "038ca560ab3f",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "b0bb9f462bed",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "8bd223d8b188",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "6c5951ce9581",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "3f3fb21cb8a0",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "8bbde5d5143c",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "bc3ced6fed84",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "acb2b144126a",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "593c31f66bc2",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "a2863d75c9f1",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "0289c0ce150c",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "1f71e00936ba",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "f300c8985a65",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "5070cb22e422",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "4d5e8575a56b",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "c1848c4151a0",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "8b81e6977dc8",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "dc5b28bb85a2",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "a0a02de927e0",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "f68fd579acfa",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "cc7aa9380c98",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "500ea789f1b4",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "8a3641bab92a",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "26a3a56d5958",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "26c9d1e43dea",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "71dfa217746a",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "caa4c6b6e93b",
      "stage_at_death": "ingested",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": true
    },
    {
      "job_id": "cc009d66e156",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "a07f08f9e95e",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "9b0f4223adf4",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "a441ca664bc0",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "362b20ac9d38",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "71dab2d49ba3",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "9ca7721eb8e0",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "e8872d4d1562",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "507a05c5cb1a",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "509010d15559",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "22e649b2a41c",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "80edc9238788",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "56ec584beb1b",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "b96be342f183",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "1facf8bac8ee",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "6b227daeb97c",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "bc635b1eb2a0",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "1ad9abf52c9a",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "028c68337c0e",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "06ab37121717",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "2031469941bf",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "01fa08d26754",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "8a3d32901a20",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "5d9d0ae42d01",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "ef26e778299e",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "9ea51dfbea46",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "6d083ce25381",
      "stage_at_death": null,
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "c7c2e3d231ba",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "6ee1977d2057",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "3aba3ea5313f",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "273b2806b077",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "025fcb5dbf9c",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "8cb89e21f95d",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "468148cce57b",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "384fd782d616",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "5a505e8785da",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "12a5e5aa3347",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "7570dda1e6be",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "d3e34c12f7dc",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "621c25b2a8bf",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "c152247e9943",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "2a35917581eb",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "2031839f0a5d",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "a63d05fbe1ff",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "7d4a1a31be26",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "f7bd028f47c7",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "e4daf3618e7c",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "ce857a9ffe02",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "dc3b2c5d2edd",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "dfe0755aa32e",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "b0bdb5bbb769",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "a3f63e3a42f9",
      "stage_at_death": "ingested",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": true
    },
    {
      "job_id": "7de2e335940d",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "30b12f5f62c5",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "f3c5e5e0c755",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "417b121507e5",
      "stage_at_death": "ingested",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": true
    },
    {
      "job_id": "d6828bbae4ff",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "53b4b476d076",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "239b1d961c29",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "fdbc1b9c1566",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "572c76da81d2",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "7ea3984ba4ed",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "b34a7982630d",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "17f4d73b71ae",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "6c00e4b03c3c",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "b8864f155609",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "7ca9c1e488b0",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "301b5ccf3789",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "72b3f7bd9286",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    },
    {
      "job_id": "81069bff80c5",
      "stage_at_death": "ingesting",
      "state_after_recovery": "done",
      "attempts_after_recovery": 2,
      "resumed_from_checkpoint": false
    }
  ],
  "verdict": "PASS"
}
```
