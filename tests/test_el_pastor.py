"""Unit tests for the el-pastor CLI, config persistence, and DoorDash provider."""

from __future__ import annotations

import io
import json
import os
import stat
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from el_pastor.auth import (
    DoorDashCredentials,
    clear_credentials,
    load_credentials,
    mask_secret,
    save_credentials,
)
from el_pastor.cli import main
from el_pastor.config import (
    UserConfig,
    apply_preset,
    load_config,
    save_config,
    set_preference,
)
from el_pastor.dd_cli import CommandResult, DoorDashCLIAdapter
from el_pastor.providers import DoorDashProvider


class TestConfigPersistence(unittest.TestCase):
    def test_defaults_and_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg = load_config(cfg_path)
            self.assertEqual(cfg.provider, "doordash")
            self.assertEqual(cfg.burrito.protein, "al pastor")
            self.assertTrue(cfg.burrito.grilled_pineapple)

            set_preference(cfg, "store", "Taqueria Los Coyotes")
            set_preference(cfg, "spice", "volcanic")
            set_preference(cfg, "guac", "false")
            set_preference(cfg, "extras", "jalapenos, radishes")
            save_config(cfg, cfg_path)

            reloaded = load_config(cfg_path)
            self.assertEqual(reloaded.store_name, "Taqueria Los Coyotes")
            self.assertEqual(reloaded.burrito.spice_level, "volcanic")
            self.assertFalse(reloaded.burrito.guacamole)
            self.assertEqual(reloaded.burrito.extras, ["jalapenos", "radishes"])

    def test_validation_errors(self) -> None:
        cfg = UserConfig()
        with self.assertRaises(ValueError):
            set_preference(cfg, "spice", "nuclear")
        with self.assertRaises(ValueError):
            set_preference(cfg, "qty", "0")
        with self.assertRaises(KeyError):
            set_preference(cfg, "nonexistent_field", "abc")

    def test_apply_preset(self) -> None:
        cfg = UserConfig()
        apply_preset(cfg, "volcanic")
        self.assertEqual(cfg.burrito.spice_level, "volcanic")
        self.assertEqual(cfg.burrito.salsa, "habanero")
        self.assertTrue(cfg.burrito.extra_meat)


class TestDoorDashProvider(unittest.TestCase):
    def test_search_url_when_no_store_url(self) -> None:
        cfg = UserConfig(store_name="Taqueria El Pastor", store_url="")
        plan = DoorDashProvider().prepare_order(cfg)
        self.assertEqual(plan.provider, "doordash")
        self.assertTrue(
            plan.checkout_url.startswith("https://www.doordash.com/search/store/")
        )
        self.assertIn("Taqueria%20El%20Pastor", plan.checkout_url)
        self.assertIn("grilled pineapple", plan.item_instructions)

    def test_direct_store_url_validated(self) -> None:
        cfg = UserConfig(
            store_url="https://www.doordash.com/store/taqueria-el-pastor-999/"
        )
        plan = DoorDashProvider().prepare_order(cfg)
        self.assertEqual(
            plan.checkout_url,
            "https://www.doordash.com/store/taqueria-el-pastor-999/",
        )

    def test_rejects_non_doordash_url(self) -> None:
        cfg = UserConfig(store_url="https://example.com/phishing")
        with self.assertRaises(ValueError):
            DoorDashProvider().prepare_order(cfg)


class TestCLI(unittest.TestCase):
    def _run(self, *args: str) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_set_prefs_order_history_and_reset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = str(Path(tmp) / "config.json")

            code, out, _ = self._run("--config", cfg_path, "set", "store", "El Farolito")
            self.assertEqual(code, 0)
            self.assertIn("store_name", out)

            code, out, _ = self._run("--config", cfg_path, "prefs")
            self.assertEqual(code, 0)
            self.assertIn("El Farolito", out)

            code, out, _ = self._run(
                "--config", cfg_path, "order", "--preset", "late-night", "--json"
            )
            self.assertEqual(code, 0)
            payload = json.loads(out)
            self.assertEqual(payload["provider"], "doordash")
            self.assertEqual(payload["store_name"], "El Farolito")
            self.assertIn("Monster Al Pastor Burrito", payload["item_title"])

            code, out, _ = self._run("--config", cfg_path, "history")
            self.assertEqual(code, 0)
            self.assertIn("El Farolito", out)

            code, out, _ = self._run("--config", cfg_path, "reset", "--yes")
            self.assertEqual(code, 0)
            self.assertIn("Reset preferences", out)


class TestAuthCredentials(unittest.TestCase):
    def _run(self, *args: str) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_save_load_permissions_and_masking(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            creds_path = Path(tmp) / "credentials.json"
            creds = DoorDashCredentials(
                email="burrito@example.com",
                auth_mode="api_token",
                session_token="dd_secret_token_12345",
            )
            save_credentials(creds, creds_path)
            mode = stat.S_IMODE(os.stat(creds_path).st_mode)
            self.assertEqual(mode, 0o600)

            loaded = load_credentials(creds_path)
            self.assertEqual(loaded.email, "burrito@example.com")
            self.assertEqual(loaded.session_token, "dd_secret_token_12345")
            self.assertEqual(mask_secret(loaded.session_token), "dd_...345")

            self.assertTrue(clear_credentials(creds_path))
            self.assertFalse(creds_path.exists())

    def test_auth_cli_and_order_integration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = str(Path(tmp) / "config.json")
            creds_path = str(Path(tmp) / "credentials.json")

            code, out, _ = self._run(
                "--credentials",
                creds_path,
                "auth",
                "login",
                "--email",
                "taylor@example.com",
                "--mode",
                "api_token",
                "--token",
                "supersecret999",
            )
            self.assertEqual(code, 0)
            self.assertIn("0600", out)

            code, out, _ = self._run("--credentials", creds_path, "auth", "status")
            self.assertEqual(code, 0)
            self.assertIn("taylor@example.com", out)
            self.assertIn("sup...999", out)
            self.assertNotIn("supersecret999", out)

            code, out, _ = self._run(
                "--config",
                cfg_path,
                "--credentials",
                creds_path,
                "order",
                "--dry-run",
                "--json",
            )
            self.assertEqual(code, 0)
            payload = json.loads(out)
            self.assertEqual(payload["account_email"], "taylor@example.com")
            self.assertEqual(payload["auth_mode"], "api_token")

            code, out, _ = self._run("--credentials", creds_path, "auth", "logout")
            self.assertEqual(code, 0)
            self.assertIn("Removed", out)


class TestDoorDashCLIAdapter(unittest.TestCase):
    def _run(self, *args: str) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_build_order_commands_with_and_without_ids(self) -> None:
        captured: list[list[str]] = []

        def fake_runner(args: list[str]) -> CommandResult:
            captured.append(list(args))
            return CommandResult(args=list(args), returncode=0, stdout="{}", stderr="")

        adapter = DoorDashCLIAdapter(binary="dd-cli", runner=fake_runner)
        cfg = UserConfig(store_name="El Farolito")
        cmds = adapter.build_order_commands(cfg)
        self.assertEqual(len(cmds), 2)
        self.assertEqual(cmds[0][:2], ["dd-cli", "find-item-across-retailers"])
        self.assertEqual(cmds[1][:3], ["dd-cli", "cart", "add-items"])

        cfg.dd_store_id = "12345"
        cfg.dd_item_id = "98765"
        cmds_with_ids = adapter.build_order_commands(cfg)
        self.assertEqual(len(cmds_with_ids), 1)
        self.assertIn("--store-id", cmds_with_ids[0])
        self.assertIn("12345", cmds_with_ids[0])
        self.assertIn("--item-id", cmds_with_ids[0])
        self.assertIn("98765", cmds_with_ids[0])

        res = adapter.list_addresses()
        self.assertEqual(res.returncode, 0)
        self.assertEqual(captured[-1], ["dd-cli", "address", "list", "--json-output"])

    def test_dd_plan_and_order_via_dd_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = str(Path(tmp) / "config.json")
            self._run("--config", cfg_path, "set", "store_id", "555")
            self._run("--config", cfg_path, "set", "item_id", "777")

            code, out, _ = self._run("--config", cfg_path, "dd", "plan")
            self.assertEqual(code, 0)
            self.assertIn("dd-cli cart add-items", out)
            self.assertIn("--store-id 555", out)
            self.assertIn("--item-id 777", out)

            code, out, _ = self._run(
                "--config", cfg_path, "order", "--via", "dd-cli", "--dry-run"
            )
            self.assertEqual(code, 0)
            self.assertIn("DoorDash CLI (`dd-cli`) Execution Plan:", out)
            self.assertIn("--item-id 777", out)

    def test_provider_commands_and_ascii_art(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = str(Path(tmp) / "config.json")
            creds_path = str(Path(tmp) / "credentials.json")

            code, out, _ = self._run("--config", cfg_path, "provider", "list")
            self.assertEqual(code, 0)
            self.assertIn("doordash", out)
            self.assertIn("alias: dd", out)

            code, out, _ = self._run("--config", cfg_path, "provider", "set", "dd")
            self.assertEqual(code, 0)
            self.assertIn("'doordash'", out)

            code, out, _ = self._run(
                "--config",
                cfg_path,
                "--credentials",
                creds_path,
                "login",
                "--local",
                "--email",
                "vip@example.com",
                "--mode",
                "browser_session",
                "--browser-profile",
                "default",
            )
            self.assertEqual(code, 0)
            self.assertIn("TAQUERIA VIP PASS ACTIVATED!", out)

            code, out, _ = self._run()
            self.assertEqual(code, 0)
            self.assertIn("100% TROMPO  |  HOT SALSA  |  EXTRA GUAC", out)


if __name__ == "__main__":
    unittest.main()
