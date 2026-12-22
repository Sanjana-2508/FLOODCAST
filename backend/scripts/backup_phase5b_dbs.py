"""Create verified SHA-256 backups of existing FloodCast SQLite databases before Phase 5B."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_INDIA_DIR = PROJECT_ROOT / "data" / "processed" / "india"
BACKUP_DIR = PROCESSED_INDIA_DIR / "_backup_pre_phase5b"

TARGET_DBS = [
    "cwc_india.sqlite3",
    "cwc_expanded_india.sqlite3",
    "karnataka_discharge.sqlite3",
]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def create_verified_backups() -> dict:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    manifest: dict = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "databases": {},
        "total_existing_stations": 0,
    }

    for name in TARGET_DBS:
        src = PROCESSED_INDIA_DIR / name
        if not src.exists():
            raise FileNotFoundError(f"Missing required existing DB: {src}")

        dst = BACKUP_DIR / name
        src_hash = _sha256_file(src)
        if not dst.exists() or _sha256_file(dst) != src_hash:
            shutil.copy2(src, dst)
        dst_hash = _sha256_file(dst)
        if src_hash != dst_hash:
            raise RuntimeError(f"Backup checksum mismatch for {name}")

        conn = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
        try:
            st_count = int(conn.execute("SELECT COUNT(*) FROM stations").fetchone()[0])
            obs_table = "observations"
            obs_count = int(conn.execute(f"SELECT COUNT(*) FROM {obs_table}").fetchone()[0])
        finally:
            conn.close()

        manifest["databases"][name] = {
            "source": str(src),
            "backup": str(dst),
            "bytes": src.stat().st_size,
            "sha256": src_hash,
            "verified": True,
            "stations": st_count,
            "observations": obs_count,
        }
        manifest["total_existing_stations"] += st_count

    manifest_path = BACKUP_DIR / "backup_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    print(json.dumps(create_verified_backups(), indent=2))
