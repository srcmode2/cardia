# Audit-chain compatibility (real CinC 2017 records)

- Legacy writer (pre-trace code): 300 patients+ingests
- Verify legacy rows with current code: chained 1274, breaks 0
- Current code extends the same DB: 300 more ingests, traced audit rows 1264
- Mixed chain verify: chained 2538, breaks 0
- Result: PASS
