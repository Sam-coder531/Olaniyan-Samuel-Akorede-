#!/usr/bin/env python3
"""Generate a CycloneDX-shaped SBOM (JSON) from the installed environment.

Self-contained: uses importlib.metadata only — no external SBOM tooling
required (optional pip-audit runs separately in scripts/supply_chain.sh).
Every installed distribution is recorded with name, version, and license
when the metadata provides it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sys
from datetime import datetime, timezone
from importlib import metadata


def component_for(dist: metadata.Distribution) -> dict:
    meta = dist.metadata
    license_field = meta.get("License") or ""
    if len(license_field) > 64:          # full license TEXT, not an id
        license_field = ""
    licenses = []
    if license_field:
        licenses.append({"license": {"name": license_field}})
    classifiers = [
        c for c in meta.get_all("Classifier") or []
        if c.startswith("License ::")
    ]
    if not licenses and classifiers:
        licenses.append({"license": {"name": classifiers[0].split(" :: ")[-1]}})
    entry = {
        "type": "library",
        "name": dist.metadata["Name"],
        "version": dist.version,
        "purl": "pkg:pypi/"
        + (dist.metadata["Name"] or "").lower().replace(" ", "-")
        + "@" + dist.version,
    }
    if licenses:
        entry["licenses"] = licenses
    return entry


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="sbom.cdx.json")
    ap.add_argument("--product-name", default="frontier-ai-stack")
    args = ap.parse_args()

    dists = sorted(metadata.distributions(), key=lambda d: (
        d.metadata["Name"] or "").lower())
    components = []
    seen: set[tuple[str, str]] = set()
    for dist in dists:
        name = dist.metadata["Name"]
        if not name:
            continue
        key = (name.lower(), dist.version)
        if key in seen:
            continue
        seen.add(key)
        components.append(component_for(dist))

    doc = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "tools": [{"name": "frontier-gen-sbom", "version": "1.0.0"}],
            "component": {
                "type": "application",
                "name": args.product_name,
                "version": "0.1.0",
            },
            "properties": [
                {"name": "python", "value": platform.python_version()},
                {"name": "platform", "value": platform.platform()},
            ],
        },
        "components": components,
    }
    # stable content hash for CI comparison
    blob = json.dumps(doc, sort_keys=True).encode()
    doc["metadata"]["properties"].append(
        {"name": "sbom_sha256", "value": hashlib.sha256(blob).hexdigest()}
    )
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2)
    print(f"SBOM: {len(components)} components -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
