#!/usr/bin/env bash
# Extract a local Protomaps basemap for the current AOI (Phases 1-4: the U.S. border states and
# all of Mexico), plus fonts and sprites,
# so the map makes no third-party requests at runtime (CLAUDE.md "Do not": outbound calls).
#
# Output (gitignored):
#   data/basemap/aoi.pmtiles           vector tiles, OpenStreetMap data (ODbL)
#   data/basemap/fonts/<stack>/*.pbf   glyphs (SIL OFL), from protomaps/basemaps-assets
#   data/basemap/sprites/v4/*          sprite sheets
#
# Env overrides: MAXZOOM (default 13), BUILD (default: latest, e.g. 20261111.pmtiles),
# DRY_RUN=1 (print the extract's size and stop).
#
# 2026-12-04: widened from the Phase 1 AOI (-124.91,21.72,-93.01,42.50) to Phases 1 and 2, so
# southern Mexico, Chiapas and the Yucatán have full detail. Central America is Phase 5; the box
# only clips its edges as map tiles, no AOI change.
set -euo pipefail

cd "$(dirname "$0")/.."
OUT=data/basemap
MAXZOOM="${MAXZOOM:-13}"
mkdir -p "$OUT"

command -v pmtiles >/dev/null || { echo "pmtiles CLI not found: brew install pmtiles" >&2; exit 1; }

if [[ -z "${BUILD:-}" ]]; then
  BUILD=$(curl -fsS --max-time 30 https://build-metadata.protomaps.dev/builds.json \
    | python3 -c "import json,sys; print(sorted(b['key'] for b in json.load(sys.stdin))[-1])")
fi

# Bounding box of the Phase 1 and 2 AOIs plus a 0.5° buffer, from the committed GeoJSON.
BBOX=$(uv run --project backend python - <<'PY'
import json
from shapely.geometry import shape
from shapely.ops import unary_union
features = [
    f
    for name in ("aoi_phase1", "aoi_phase2")
    for f in json.load(open(f"data/reference/{name}.geojson"))["features"]
]
b = unary_union([shape(f["geometry"]) for f in features]).bounds
print(",".join(f"{v:.2f}" for v in (b[0] - 0.5, b[1] - 0.5, b[2] + 0.5, b[3] + 0.5)))
PY
)

if [[ -n "${DRY_RUN:-}" ]]; then
  pmtiles extract "https://build.protomaps.com/${BUILD}" "${OUT}/aoi.pmtiles.part" \
    --bbox="${BBOX}" --maxzoom="${MAXZOOM}" --dry-run
  exit 0
fi

echo "Extracting Protomaps build ${BUILD}, bbox ${BBOX}, maxzoom ${MAXZOOM} -> ${OUT}/aoi.pmtiles"
pmtiles extract "https://build.protomaps.com/${BUILD}" "${OUT}/aoi.pmtiles.part" \
  --bbox="${BBOX}" --maxzoom="${MAXZOOM}"
mv "${OUT}/aoi.pmtiles.part" "${OUT}/aoi.pmtiles"

echo "Fetching fonts and sprites from protomaps/basemaps-assets"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
curl -fsSL --max-time 300 -o "$TMP/assets.tar.gz" \
  https://github.com/protomaps/basemaps-assets/archive/refs/heads/main.tar.gz
tar -xzf "$TMP/assets.tar.gz" -C "$TMP"
rm -rf "${OUT}/fonts" "${OUT}/sprites"
cp -R "$TMP"/basemaps-assets-main/fonts "${OUT}/fonts"
cp -R "$TMP"/basemaps-assets-main/sprites "${OUT}/sprites"

cat > "${OUT}/BUILD_INFO.txt" <<EOF
protomaps_build=${BUILD}
bbox=${BBOX}
maxzoom=${MAXZOOM}
extracted=$(date -u +%Y-%m-%dT%H:%M:%SZ)
attribution=© OpenStreetMap contributors (ODbL); Protomaps
EOF

du -sh "${OUT}/aoi.pmtiles" "${OUT}/fonts" "${OUT}/sprites"
echo "Basemap ready."
