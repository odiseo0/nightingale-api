from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid7

from scripts.seed.config import SeedConfig, validate_database_uri
from scripts.seed.engine import (
    SeedContext,
    compute_schedule_dates,
    validate_planned_operations,
)
from scripts.seed.levels import builders_for_profile
from scripts.seed.state import SeedManifest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_CONFIG = ROOT / "scripts/seed/general_medicine.example.json"
PEDIATRICS_CONFIG = ROOT / "scripts/seed/pediatrics.example.json"


class SeedScriptTests(unittest.TestCase):
    def run_cli(self, *, args: list[str], env_extra: dict[str, str] | None = None):
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.upper().startswith(("SEED_", "BOOTSTRAP_", "OIDC_", "DB_", "POOL_"))
            and k.upper() != "SQLALCHEMY_DATABASE_URI"
        }
        env["PYTHONPATH"] = str(ROOT)
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            [sys.executable, "-m", "scripts.seed", *args],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )

    def test_help_needs_no_database_or_oidc_configuration(self):
        result = self.run_cli(args=["--help"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--config", result.stdout)
        self.assertIn("--level", result.stdout)
        self.assertIn("--dry-run", result.stdout)

    def test_dry_run_validates_all_levels_across_all_weekdays(self):
        for cfg_path in (EXAMPLE_CONFIG, PEDIATRICS_CONFIG):
            config = SeedConfig.model_validate_json(
                cfg_path.read_text(encoding="utf-8")
            )
            assert config.issuer is not None
            builders = builders_for_profile(config.profile)

            for offset in range(7):
                base = date(2026, 12, 7) + timedelta(days=offset)
                with self.subTest(
                    profile=config.profile,
                    base_date=base.isoformat(),
                    weekday=base.isoweekday(),
                ):
                    manifest = SeedManifest(
                        profile_key=config.profile_key(config.issuer),
                        base_date=base.isoformat(),
                    )
                    ctx = SeedContext(
                        config=config,
                        manifest=manifest,
                        base_date=base,
                        tz_name=config.practice.time_zone,
                        account_id=uuid7(),
                        professional_id=uuid7(),
                        owner_user_id=uuid7(),
                        assistant_user_id=uuid7(),
                        owner_device_id=manifest.device_id("owner"),
                        assistant_device_id=manifest.device_id("assistant"),
                        dates=compute_schedule_dates(base),
                    )
                    for lvl in range(4):
                        builders[lvl](ctx)

                    validate_planned_operations(ctx.planned, manifest)

                    specialty_ops = [
                        op
                        for op in ctx.planned
                        if op.action == "UpdateAccountSpecialtyModules"
                    ]
                    if config.profile == "pediatrics":
                        self.assertEqual(len(specialty_ops), 1)
                    else:
                        self.assertEqual(len(specialty_ops), 0)

                    # Verify all generated entity & operation UUIDs are UUIDv7
                    for raw_id in (
                        *manifest.entities.values(),
                        *manifest.operations.values(),
                    ):
                        self.assertEqual(UUID(raw_id).version, 7)

                    # Track minor_without_document patients
                    minor_patient_ids: set[str] = set()
                    for op in ctx.planned:
                        if (
                            op.action == "RegisterPatient"
                            and op.payload.get("identificationBasis")
                            == "minor_without_document"
                        ):
                            minor_patient_ids.add(str(op.entity_key))

                    # Verify assistant never sends bookingReason and minors carry responsibleContactId
                    for op in ctx.planned:
                        if op.action == "CreateAppointment":
                            if op.actor == "assistant":
                                self.assertNotIn("bookingReason", op.payload)
                            if op.payload["patientId"] in minor_patient_ids:
                                self.assertIn("responsibleContactId", op.payload)

                    # Track active appointment intervals and blocks to assert zero overlap
                    blocks: list[tuple[datetime, datetime]] = []
                    active_appts: dict[str, tuple[datetime, datetime]] = {}
                    for op in ctx.planned:
                        if op.action == "CreateScheduleBlock":
                            blocks.append(
                                (
                                    datetime.fromisoformat(op.payload["startsAt"]),
                                    datetime.fromisoformat(op.payload["endsAt"]),
                                )
                            )
                        elif op.action == "CreateAppointment":
                            active_appts[str(op.entity_key)] = (
                                datetime.fromisoformat(op.payload["startsAt"]),
                                datetime.fromisoformat(op.payload["endsAt"]),
                            )
                        elif op.action == "RescheduleAppointment":
                            active_appts[str(op.entity_key)] = (
                                datetime.fromisoformat(op.payload["startsAt"]),
                                datetime.fromisoformat(op.payload["endsAt"]),
                            )
                        elif op.action == "CancelAppointment":
                            active_appts.pop(str(op.entity_key), None)

                    intervals = sorted(active_appts.values(), key=lambda pair: pair[0])
                    for i in range(len(intervals) - 1):
                        self.assertLessEqual(
                            intervals[i][1],
                            intervals[i + 1][0],
                            f"Overlapping appointments on {base}: {intervals[i]} vs {intervals[i+1]}",
                        )

                    for apt_start, apt_end in intervals:
                        for blk_start, blk_end in blocks:
                            overlaps = apt_start < blk_end and blk_start < apt_end
                            self.assertFalse(
                                overlaps,
                                f"Appointment {(apt_start, apt_end)} overlaps block {(blk_start, blk_end)}",
                            )

    def test_cli_dry_run_all_levels(self):
        (ROOT / ".tmp").mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="seed-cli-", dir=ROOT / ".tmp") as tmp_dir:
            for cfg_path, expected_profile in (
                (EXAMPLE_CONFIG, "general_medicine"),
                (PEDIATRICS_CONFIG, "pediatrics"),
            ):
                for level in (0, 1, 2, 3):
                    with self.subTest(profile=expected_profile, level=level):
                        manifest_path = Path(tmp_dir) / f"{expected_profile}-{level}.json"
                        result = self.run_cli(
                            args=[
                                "--config",
                                str(cfg_path),
                                "--level",
                                str(level),
                                "--base-date",
                                "2026-12-13",
                                "--manifest",
                                str(manifest_path),
                                "--dry-run",
                            ]
                        )
                        self.assertEqual(result.returncode, 0, result.stderr)
                        data = json.loads(result.stdout)
                        self.assertEqual(data["mode"], "dry_run")
                        self.assertEqual(data["profile"], expected_profile)
                        self.assertEqual(data["level"], level)
                        self.assertGreater(data["operations"]["total"], 0)

    def test_invalid_database_uri_does_not_leak_credentials(self):
        secret = "SuperSecretCloudPassword2026!"
        for bad_uri in (
            f"not-a-url-{secret}",
            f"postgresql://user:{secret}@cloud.example.com/db",
            f"postgresql+asyncpg://user:{secret}@cloud.example.com:99999/db",
        ):
            with self.subTest(uri=bad_uri.split(":", 1)[0]):
                with self.assertRaises(ValueError) as ctx:
                    validate_database_uri(bad_uri)
                self.assertNotIn(secret, str(ctx.exception))

        result = self.run_cli(
            args=["--config", str(EXAMPLE_CONFIG), "--level", "0"],
            env_extra={
                "SEED_DATABASE_URI": f"postgresql://user:{secret}@cloud.example.com/db"
            },
        )
        self.assertEqual(result.returncode, 2)
        self.assertNotIn(secret, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_manifest_persistence_and_profile_isolation(self):
        with TemporaryDirectory(prefix="seed-test-", dir=ROOT / ".tmp") as tmp_dir:
            manifest_path = Path(tmp_dir) / "manifest.json"
            m1 = SeedManifest.load(
                manifest_path, profile_key="profile-a", base_date="2026-12-13"
            )
            pat_id = m1.entity_id("pat:maria")
            op_id = m1.operation_id("l2:register_pat:maria")
            m1.save(manifest_path)

            m2 = SeedManifest.load(
                manifest_path, profile_key="profile-a", base_date="2026-12-14"
            )
            self.assertEqual(m2.entity_id("pat:maria"), pat_id)
            self.assertEqual(m2.operation_id("l2:register_pat:maria"), op_id)

            with self.assertRaises(ValueError):
                SeedManifest.load(
                    manifest_path, profile_key="profile-b", base_date="2026-12-13"
                )


if __name__ == "__main__":
    unittest.main()
