"""Generate SBOM from actually installed distributions. No invented versions."""
import importlib.metadata as md, json
pkgs = sorted({d.metadata["Name"].lower(): d.version for d in md.distributions()
               if d.metadata.get("Name")}.items())
print(json.dumps({"format": "cardia-sbom-v1", "packages":
                  [{"name": n, "version": v} for n, v in pkgs]}, indent=1))
