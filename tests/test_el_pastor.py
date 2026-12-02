"""Unit tests for the el-pastor CLI, config persistence, and DoorDash provider."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from el_pastor.cli import main
from el_pastor.config import (
    UserConfig,
    apply_preset,
    load_config,
    save_config,
    set_preference,
)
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


if __name__ == "__main__":
    unittest.main()
