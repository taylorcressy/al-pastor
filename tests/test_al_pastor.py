"""Unit tests for the al-pastor CLI, config persistence, and DoorDash provider."""

from __future__ import annotations

import io
import json
import os
import stat
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from al_pastor.auth import (
    DoorDashCredentials,
    clear_credentials,
    load_credentials,
    mask_secret,
    save_credentials,
)
from al_pastor.cli import main
from al_pastor.config import (
    UserConfig,
    apply_preset,
    load_config,
    save_config,
    set_preference,
)
from al_pastor.dd_cli import CommandResult, DoorDashCLIAdapter
from al_pastor.providers import DoorDashProvider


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
        cfg = UserConfig(store_name="Taqueria Al Pastor", store_url="")
        plan = DoorDashProvider().prepare_order(cfg)
        self.assertEqual(plan.provider, "doordash")
        self.assertTrue(
            plan.checkout_url.startswith("https://www.doordash.com/search/store/")
        )
        self.assertIn("Taqueria%20Al%20Pastor", plan.checkout_url)
        self.assertIn("grilled pineapple", plan.item_instructions)

    def test_direct_store_url_validated(self) -> None:
        cfg = UserConfig(
            store_url="https://www.doordash.com/store/taqueria-al-pastor-999/"
        )
        plan = DoorDashProvider().prepare_order(cfg)
        self.assertEqual(
            plan.checkout_url,
            "https://www.doordash.com/store/taqueria-al-pastor-999/",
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

    def test_headless_login_uses_start_and_finish(self) -> None:
        from unittest import mock
        from al_pastor import cli

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = str(Path(tmp) / "config.json")
            calls: list[list[str]] = []

            def fake_run(cmd: list[str], **_kwargs: object) -> mock.MagicMock:
                calls.append(list(cmd))
                res = mock.MagicMock()
                res.returncode = 0
                res.stdout = ""
                res.stderr = ""
                return res

            with (
                mock.patch.object(cli, "_has_graphical_browser", return_value=False),
                mock.patch.object(cli.DoorDashCLIAdapter, "is_available", return_value=True),
                mock.patch.object(cli.subprocess, "run", side_effect=fake_run),
                mock.patch.object(cli.sys.stdin, "isatty", return_value=False),
            ):
                code, out, _ = self._run("--config", cfg_path, "login")
                self.assertEqual(code, 0)
                self.assertEqual(calls[-1][-2:], ["login", "--start"])

                code, out, _ = self._run(
                    "--config", cfg_path, "login", "--finish", "abc123"
                )
                self.assertEqual(code, 0)
                self.assertIn("TAQUERIA VIP PASS ACTIVATED!", out)
                self.assertEqual(calls[-1][-3:], ["login", "--finish", "abc123"])

    def test_keychain_unavailable_falls_back_to_export_token_and_saves_creds(self) -> None:
        from unittest import mock
        from al_pastor import cli

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = str(Path(tmp) / "config.json")
            creds_path = Path(tmp) / "credentials.json"
            calls: list[list[str]] = []

            def fake_run(cmd: list[str], **_kwargs: object) -> mock.MagicMock:
                calls.append(list(cmd))
                res = mock.MagicMock()
                if cmd[-2:] == ["login", "--start"] or cmd[-3:-1] == ["login", "--finish"]:
                    res.returncode = 1
                    res.stdout = ""
                    res.stderr = "Error: Keychain unavailable. dd-cli requires keychain access."
                elif cmd[-2:] == ["export-token", "--start"]:
                    res.returncode = 0
                    res.stdout = "Open this URL: https://identity.doordash.com/auth"
                    res.stderr = ""
                elif cmd[-4:-1] == ["--json-output", "export-token", "--finish"]:
                    res.returncode = 0
                    res.stdout = json.dumps(
                        {
                            "access_token": "dd_tok_super_secret_123",
                            "expires_at": "2026-12-05T18:00:00Z",
                        }
                    )
                    res.stderr = ""
                else:
                    res.returncode = 0
                    res.stdout = ""
                    res.stderr = ""
                return res

            with (
                mock.patch.object(cli, "_has_graphical_browser", return_value=False),
                mock.patch.object(cli.DoorDashCLIAdapter, "is_available", return_value=True),
                mock.patch.object(cli.subprocess, "run", side_effect=fake_run),
                mock.patch.object(cli.sys.stdin, "isatty", return_value=False),
            ):
                code, out, _ = self._run(
                    "--config", cfg_path, "--credentials", str(creds_path), "login"
                )
                self.assertEqual(code, 0)
                self.assertIn("https://identity.doordash.com/auth", out)
                self.assertEqual(calls[-1][-2:], ["export-token", "--start"])

                code, out, _ = self._run(
                    "--config",
                    cfg_path,
                    "--credentials",
                    str(creds_path),
                    "login",
                    "--finish",
                    "code_xyz",
                )
                self.assertEqual(code, 0)
                self.assertIn("TAQUERIA VIP PASS ACTIVATED!", out)
                self.assertIn("Logged in until", out)
                self.assertEqual(
                    calls[-1][-4:], ["--json-output", "export-token", "--finish", "code_xyz"]
                )

                saved = load_credentials(creds_path)
                self.assertEqual(saved.auth_mode, "api_token")
                self.assertEqual(saved.session_token, "dd_tok_super_secret_123")

    def test_adapter_injects_dd_cli_access_token_env(self) -> None:
        from unittest import mock
        from al_pastor import dd_cli

        captured_env: dict[str, str] = {}

        def fake_subprocess_run(
            cmd: list[str], *, env: dict[str, str] | None = None, **_kwargs: object
        ) -> mock.MagicMock:
            if env:
                captured_env.update(env)
            res = mock.MagicMock()
            res.returncode = 0
            res.stdout = "[]"
            res.stderr = ""
            return res

        with (
            mock.patch.dict(os.environ, {}, clear=False),
            mock.patch.object(dd_cli.subprocess, "run", side_effect=fake_subprocess_run),
        ):
            os.environ.pop("DD_CLI_ACCESS_TOKEN", None)
            adapter = DoorDashCLIAdapter(binary="dd-cli", access_token="tok_from_creds")
            adapter.list_addresses()
            self.assertEqual(captured_env.get("DD_CLI_ACCESS_TOKEN"), "tok_from_creds")


class TestOAuthCallbackServer(unittest.TestCase):
    def test_parse_callback_target_extracts_port_and_path(self) -> None:
        from al_pastor.oauth_callback import parse_callback_target

        sample = (
            "https://identity.doordash.com/authorize?"
            "redirect_uri=http%3A%2F%2Flocalhost%3A4180%2Foauth2%2Fcallback&state=abc"
        )
        self.assertEqual(parse_callback_target(sample), (4180, "/oauth2/callback"))
        self.assertEqual(parse_callback_target("no url here"), (4180, "/oauth2/callback"))

    def test_server_captures_callback_url(self) -> None:
        from urllib.request import urlopen
        from al_pastor.oauth_callback import OAuthCallbackServer

        with OAuthCallbackServer(port=0, path="/oauth2/callback") as server:
            self.assertGreater(server.port, 0)
            url = f"http://127.0.0.1:{server.port}/oauth2/callback?code=abc123&state=xyz"
            with urlopen(url, timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                body = resp.read().decode("utf-8")
                self.assertIn("Signed in to Al Pastor", body)

            self.assertTrue(server.event.wait(timeout=2.0))
            self.assertEqual(
                server.received_url,
                f"http://localhost:{server.port}/oauth2/callback?code=abc123&state=xyz",
            )


class TestGuidedSearch(unittest.TestCase):
    def test_search_picks_restaurant_customizes_and_saves(self) -> None:
        from unittest import mock
        from al_pastor import cli

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            creds_path = Path(tmp) / "credentials.json"

            all_stores = [
                {
                    "store_id": "111",
                    "name": "Taqueria Uno",
                    "average_rating": 4.7,
                    "delivery_time": "20-30 min",
                },
                {
                    "store_id": "222",
                    "name": "El Farolito",
                    "average_rating": 4.9,
                    "delivery_time": "15-25 min",
                },
                {
                    "store_id": "333",
                    "name": "La Taqueria",
                    "average_rating": 4.8,
                    "delivery_time": "25-35 min",
                },
            ]

            def fake_search(
                self: DoorDashCLIAdapter,
                query: str,
                *,
                limit: int = 8,
                **_kwargs: object,
            ) -> CommandResult:
                return CommandResult(
                    args=["dd-cli", "--json-output", "search", "--query", query],
                    returncode=0,
                    stdout=json.dumps({"stores": all_stores[:limit]}),
                    stderr="",
                )

            # Page size 2: type 'next' to load #3, pick #3, then 18 burrito prompts, save 'y', order now 'n'
            inputs = ["next", "3", "", "", "", "", "", "verde", "hot"] + [""] * 11 + ["y", "n"]

            with (
                mock.patch.object(cli.DoorDashCLIAdapter, "is_available", return_value=True),
                mock.patch.object(
                    cli.DoorDashCLIAdapter,
                    "default_address",
                    return_value=("addr-1", "123 Mission St, San Francisco, CA"),
                ),
                mock.patch.object(cli.DoorDashCLIAdapter, "search_restaurants", fake_search),
                mock.patch("builtins.input", side_effect=inputs),
            ):
                buf_out = io.StringIO()
                buf_err = io.StringIO()
                with redirect_stdout(buf_out), redirect_stderr(buf_err):
                    code = main(
                        [
                            "--config",
                            str(cfg_path),
                            "--credentials",
                            str(creds_path),
                            "search",
                            "--limit",
                            "2",
                        ]
                    )

            self.assertEqual(code, 0)
            out = buf_out.getvalue()
            self.assertIn('Searching near your address "123 Mission St, San Francisco, CA"...', out)
            self.assertIn("La Taqueria", out)
            self.assertIn("Saved!", out)

            saved = load_config(cfg_path)
            self.assertEqual(saved.store_name, "La Taqueria")
            self.assertEqual(saved.dd_store_id, "333")
            self.assertEqual(saved.burrito.salsa, "verde")
            self.assertEqual(saved.burrito.spice_level, "hot")


if __name__ == "__main__":
    unittest.main()
