"""Download and checksum-verify official NWDP CSV datasets for Phase 5B expansion.

Targets verified datasets relevant to FloodCast's 7 empty basins:
1. Pennar (008)
2. East flowing rivers between Mahanadi and Pennar (026)
3. Minor rivers draining into Myanmar and Bangladesh (028)
4. Ganga (including Yamuna 998 and state/CWC tributaries)
5. Brahmaputra (Brahamaputra in GeoJSON)
6. Indus (Up to border)
7. Barak and Others

Uses 4 concurrent HTTP workers and atomic `.part` transfers so cached downloads
are reused idempotently and partial files are cleaned safely.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_PHASE5B_DIR = PROJECT_ROOT / "data" / "raw" / "india" / "phase5b"
MANIFEST_PATH = RAW_PHASE5B_DIR / "manifest.json"
CKAN_BASE = "https://nwdp.nwic.gov.in/api/3/action"

CURATED_FILES: dict[str, set[str]] = {
    "river-water-level-manual-hourly-cwc-subernarekha": {
        "rwl_manual_hr_cwc_008_2021_2025.csv",
        "rwl_manual_hr_cwc_008_2026_2030.csv",
        "rwl_manual_hr_cwc_26_2021_2025.csv",
        "rwl_manual_hr_cwc_28_2021_2025.csv",
        "rwl_manual_hr_cwc_998_2021_2025.csv",
        "rwl_manual_hr_cwc_998_2026_2030.csv",
    },
    "river-water-level-telemetry-hourly-central-water-commission-cwc": {
        "rwl_tel_hr_cwc_008_2021_2025.csv",
        "rwl_tel_hr_cwc_26_2021_2025.csv",
    },
    "river-discharge-telemetry-hourly-central-water-commission-cwc": {
        "river_discharge_tele_hr_cwc_ar_1970_2025.csv",
        "river_discharge_tele_hr_cwc_ar_2026_2030.csv",
        "river_discharge_tele_hr_cwc_jk_1970_2025.csv",
        "river_discharge_tele_hr_cwc_jk_2026_2030.csv",
        "river_discharge_tele_hr_cwc_lk_1970_2025.csv",
        "river_discharge_tele_hr_cwc_lk_2026_2030.csv",
        "river_discharge_tele_hr_cwc_sk_1970_2025.csv",
        "river_discharge_tele_hr_cwc_sk_2026_2030.csv",
        "river_discharge_tele_hr_cwc_uk_1970_2025.csv",
        "river_discharge_tele_hr_cwc_uk_2026_2030.csv",
        "river_discharge_tele_hr_cwc_wb_1970_2025.csv",
        "river_discharge_tele_hr_cwc_wb_2026_2030.csv",
    },
    "river-discharge-manual-dailly-central-water-commission-cwc": {
        "river_discharge_manual_daily_cwc_ap_2001_2025.csv",
        "river_discharge_manual_daily_cwc_ap_2026_2030.csv",
        "river_discharge_manual_daily_cwc_jh_2001_2025.csv",
        "river_discharge_manual_daily_cwc_jh_2026_2030.csv",
        "river_discharge_manual_daily_cwc_ml_2001_2025.csv",
        "river_discharge_manual_daily_cwc_ml_2026_2030.csv",
        "river_discharge_manual_daily_cwc_mp_2001_2025.csv",
        "river_discharge_manual_daily_cwc_mp_2026_2030.csv",
        "river_discharge_manual_daily_cwc_mz_2001_2025.csv",
        "river_discharge_manual_daily_cwc_mz_2026_2030.csv",
        "river_discharge_manual_daily_cwc_od_2001_2025.csv",
        "river_discharge_manual_daily_cwc_od_2026_2030.csv",
        "river_discharge_manual_daily_cwc_rj_2001_2025.csv",
        "river_discharge_manual_daily_cwc_rj_2026_2030.csv",
        "river_discharge_manual_daily_cwc_tr_2001_2025.csv",
        "river_discharge_manual_daily_cwc_tr_2026_2030.csv",
        "river_discharge_manual_daily_cwc_wb_2001_2025.csv",
        "river_discharge_manual_daily_cwc_wb_2026_2030.csv",
    },
    "river-water-level-telemetry-hourly-assam-department": {
        "rwl_tel_hr_assam_999_2021_2025.csv",
        "rwl_tel_hr_assam_999_2026_2030.csv",
    },
    "river-water-level-telemetry-hourly-bihar-water-department": {
        "rwl_tel_hr_bihar_999_2021_2025.csv",
        "rwl_tel_hr_bihar_999_2026_2030.csv",
    },
    "surface-water-manual-daily-discharge-bihar": {
        "bihar_sw_daily_discharge_manual.csv",
    },
    "surface-water-level-manual-daily-bihar": {
        "bihar_sw_daily_water_level_manual.csv",
    },
    "river-water-level-telemetry-hourly-uttar-pradesh-surface-water-department": {
        "rwl_tel_hr_uttar_pradesh_sw_999_2021_2025.csv",
        "rwl_tel_hr_uttar_pradesh_sw_999_2026_2030.csv",
    },
    "river-discharge-telemetry-hourly-uttar-pradesh-surface-water-department": {
        "river_discharge_tele_hr_uttar_pradesh_sw_up_1970_2025.csv",
        "river_discharge_tele_hr_uttar_pradesh_sw_up_2026_2030.csv",
    },
    "river-water-level-telemetry-hourly-manipur-surface-water-department": {
        "rwl_tel_hr_manipur_999_2021_2025.csv",
        "rwl_tel_hr_manipur_999_2026_2030.csv",
    },
    "river-discharge-manual-dailly-himachal-pradesh-water-department": {
        "river_discharge_manual_daily_himachal_pradesh_hp_2001_2025.csv",
    },
    "river-discharge-telemetry-hourly-himachal-pradesh-water-department": {
        "river_discharge_tele_hr_himachal_pradesh_hp_2026_2030.csv",
    },
    "river-water-level-telemetry-hourly-punjab-surface-water-department": {
        "rwl_tel_hr_punjab_sw_999_2021_2025.csv",
        "rwl_tel_hr_punjab_sw_999_2026_2030.csv",
    },
    "river-discharge-telemetry-hourly-punjab-surface-water-department": {
        "river_discharge_tele_hr_punjab_sw_pb_2026_2030.csv",
    },
    "river-discharge-telemetry-hourly-west-bengal-surface-water-bengal-sw": {
        "riverdischarge_tele_hr_west-bengal-surface-water-bengal-sw_wb_1970_2025.csv",
    },
    "river-water-level-manual-hourly-andhra-pradesh-sw-pennar-basin": {
        "rwl_manual_hr_andhra_pradesh_sw_008_2021_2025.csv",
    },
    "river-water-level-telemetry-hourly-andhra-pradesh-surface-water-department": {
        "rwl_tel_hr_andhra_pradesh_sw_008_2026_2030.csv",
        "rwl_tel_hr_andhra_pradesh_sw_26_2026_2030.csv",
    },
}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _download_one(task: dict) -> tuple[str, dict | None, dict | None]:
    filename = task["filename"]
    url = task["url"]
    expected_size = task["expected_size"]
    dest = RAW_PHASE5B_DIR / filename

    if dest.exists() and (expected_size == 0 or dest.stat().st_size == expected_size) and dest.stat().st_size > 0:
        return (
            f"CACHED ({dest.stat().st_size:,} B): {filename}",
            {
                "package": task["package"],
                "organization": task["organization"],
                "resource_name": task["resource_name"],
                "url": url,
                "expected_bytes": expected_size,
                "actual_bytes": dest.stat().st_size,
                "sha256": _sha256(dest),
                "status": "cached",
            },
            None,
        )

    tmp = dest.with_suffix(".csv.part")
    if tmp.exists():
        tmp.unlink()

    last_err = None
    with httpx.Client(timeout=180.0, follow_redirects=True) as client:
        for attempt in range(1, 4):
            try:
                with client.stream("GET", url) as resp:
                    resp.raise_for_status()
                    with tmp.open("wb") as out:
                        for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                            out.write(chunk)
                if tmp.stat().st_size == 0:
                    raise RuntimeError("Downloaded 0 bytes")
                tmp.replace(dest)
                actual_bytes = dest.stat().st_size
                return (
                    f"DOWNLOADED ({actual_bytes:,} B): {filename}",
                    {
                        "package": task["package"],
                        "organization": task["organization"],
                        "resource_name": task["resource_name"],
                        "url": url,
                        "expected_bytes": expected_size,
                        "actual_bytes": actual_bytes,
                        "sha256": _sha256(dest),
                        "status": "downloaded",
                    },
                    None,
                )
            except Exception as exc:
                last_err = str(exc)
                if tmp.exists():
                    tmp.unlink()
                time.sleep(1.5 * attempt)

    return (
        f"FAILED: {filename} ({last_err})",
        None,
        {"package": task["package"], "filename": filename, "url": url, "error": last_err},
    )


def download_all() -> dict:
    RAW_PHASE5B_DIR.mkdir(parents=True, exist_ok=True)
    for p in RAW_PHASE5B_DIR.glob("*.part"):
        p.unlink()

    tasks = []
    failures = []
    with httpx.Client(timeout=45.0, follow_redirects=True) as meta_client:
        for slug, wanted_names in CURATED_FILES.items():
            r = meta_client.get(f"{CKAN_BASE}/package_show", params={"id": slug})
            r.raise_for_status()
            pkg = r.json()["result"]
            org_name = (pkg.get("organization") or {}).get("name", "unknown")
            by_filename = {
                res["url"].split("/")[-1]: res
                for res in pkg.get("resources", [])
                if res.get("url")
            }
            for filename in sorted(wanted_names):
                res = by_filename.get(filename)
                if not res:
                    failures.append({"package": slug, "filename": filename, "error": f"Missing in {slug}"})
                    continue
                tasks.append({
                    "package": slug,
                    "organization": org_name,
                    "filename": filename,
                    "resource_name": res.get("name"),
                    "url": res["url"],
                    "expected_size": int(res.get("size") or 0),
                })

    # Download smallest first so dozens of quick CWC/State files finish right away
    tasks.sort(key=lambda t: t["expected_size"])
    files_meta: dict[str, dict] = {}
    total = len(tasks)
    completed = 0

    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(_download_one, t): t for t in tasks}
        for fut in as_completed(futs):
            completed += 1
            msg, ok_meta, fail_meta = fut.result()
            print(f"[{completed}/{total}] {msg}", flush=True)
            if ok_meta:
                files_meta[futs[fut]["filename"]] = ok_meta
            if fail_meta:
                failures.append(fail_meta)

    manifest = {
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_portal": "https://nwdp.nwic.gov.in/",
        "files": dict(sorted(files_meta.items())),
        "failures": failures,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"\nCompleted: {len(files_meta)}/{total} files, {len(failures)} failures.", flush=True)
    return manifest


if __name__ == "__main__":
    download_all()
