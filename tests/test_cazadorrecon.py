"""Pruebas unitarias de CazadorRecon (unittest, sin dependencias extra)."""

import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

REPO_DIR = Path(__file__).resolve().parent.parent
SCRIPT = REPO_DIR / "cazadorrecon.py"
sys.path.insert(0, str(REPO_DIR))

import cazadorrecon as cz  # noqa: E402


def run_cli(*args, stdin=None):
    env = dict(os.environ)
    env["CAZADOR_RESULTS_DIR"] = os.environ.get("_TEST_RESULTS", tempfile.mkdtemp())
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=stdin, capture_output=True, text=True, encoding="utf-8", env=env, timeout=60,
    )


class BaseCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.results = Path(self._tmp.name) / "results"
        self._patch = mock.patch.object(cz, "RESULT_DIR", self.results)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        self._tmp.cleanup()

    def capture(self, func, *args, **kwargs):
        buf = io.StringIO()
        with redirect_stdout(buf):
            result = func(*args, **kwargs)
        return result, buf.getvalue()


class TestCLI(BaseCase):
    def test_help(self):
        p = run_cli("--help")
        self.assertEqual(p.returncode, 0, p.stderr)
        for flag in ("--menu", "--version", "--phone"):
            self.assertIn(flag, p.stdout)

    def test_version(self):
        p = run_cli("--version")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("21.0", p.stdout)

    def test_unknown_flag(self):
        p = run_cli("--no-existe")
        self.assertNotEqual(p.returncode, 0)

    def test_menu_flag_with_closed_stdin(self):
        p = run_cli("--menu", stdin="")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        self.assertIn("Finalizado", p.stdout)

    def test_default_menu_with_closed_stdin(self):
        p = run_cli(stdin="")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("Traceback", p.stderr)

    def test_menu_then_exit(self):
        p = run_cli(stdin="99\n9\n")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Opcion no valida", p.stdout)
        self.assertIn("Holehe", p.stdout)


class TestMenuInterrupts(BaseCase):
    def test_eof_exits_zero(self):
        with mock.patch("builtins.input", side_effect=EOFError):
            code, out = self.capture(cz.main, [])
        self.assertEqual(code, 0)
        self.assertIn("Finalizado", out)

    def test_keyboard_interrupt_exits_zero(self):
        with mock.patch("builtins.input", side_effect=["1", KeyboardInterrupt]):
            code, out = self.capture(cz.main, [])
        self.assertEqual(code, 0)

    def test_keyboard_interrupt_inside_option(self):
        with mock.patch("builtins.input", side_effect=KeyboardInterrupt):
            code, _ = self.capture(cz.main, ["--menu"])
        self.assertEqual(code, 0)


class TestPhone(BaseCase):
    def test_valid_number_function(self):
        info, out = self.capture(cz.phone_lookup, "+12025550123")
        self.assertIsNotNone(info)
        self.assertIn("Washington", info["ubicacion"])
        self.assertTrue(info["valido"])
        self.assertIn("US", info["pais_region"])
        saved = list((self.results / "phone").glob("*.txt"))
        self.assertEqual(len(saved), 1)
        self.assertIn("12025550123", saved[0].name)
        self.assertIn("Washington", saved[0].read_text(encoding="utf-8"))

    def test_invalid_number_function(self):
        info, out = self.capture(cz.phone_lookup, "no-es-un-numero")
        self.assertIsNone(info)
        self.assertIn("Numero no valido", out)
        self.assertFalse((self.results / "phone").exists())

    def test_empty_number(self):
        info, out = self.capture(cz.phone_lookup, "   ")
        self.assertIsNone(info)

    def test_injection_payload_function(self):
        marker = Path(self._tmp.name) / "pwned_marker"
        payload = f"'; touch {marker}; echo PWNED; #'"
        with mock.patch("subprocess.run", side_effect=AssertionError("no debe usar subprocess")), \
             mock.patch("os.system", side_effect=AssertionError("no debe usar os.system")):
            info, out = self.capture(cz.phone_lookup, payload)
        self.assertIsNone(info)
        self.assertFalse(marker.exists())
        self.assertNotIn("Traceback", out)

    def test_cli_phone_valid(self):
        tmp = tempfile.mkdtemp()
        with mock.patch.dict(os.environ, {"_TEST_RESULTS": tmp}):
            p = run_cli("--phone", "+12025550123")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Washington", p.stdout)
        self.assertTrue(list((Path(tmp) / "phone").glob("*.txt")))

    def test_cli_phone_invalid_no_crash(self):
        p = run_cli("--phone", "abc")
        self.assertEqual(p.returncode, 1)
        self.assertNotIn("Traceback", p.stderr + p.stdout)
        self.assertIn("Numero no valido", p.stdout)

    def test_cli_phone_injection(self):
        marker = REPO_DIR / "pwned_marker_test"
        try:
            p = run_cli("--phone", f"'; touch {marker}; echo PWNED; #'")
            self.assertNotIn("Traceback", p.stderr)
            self.assertFalse(marker.exists())
            # Si se ejecutara un shell, "PWNED" saldria solo en su propia linea.
            self.assertNotIn("\nPWNED\n", "\n" + p.stdout + "\n")
            self.assertIn("Numero no valido", p.stdout)
        finally:
            if marker.exists():
                marker.unlink()

    def test_menu_option_phone(self):
        with mock.patch("builtins.input", side_effect=["8", "+12025550123", "9"]):
            code, out = self.capture(cz.main, [])
        self.assertEqual(code, 0)
        self.assertIn("Washington", out)


class TestExternalTools(BaseCase):
    def test_missing_binary_message(self):
        cases = [
            ("sherlock", lambda: cz.username_search("sherlock", "usuario")),
            ("maigret", lambda: cz.username_search("maigret", "usuario")),
            ("holehe", lambda: cz.holehe_lookup("user@example.com")),
            ("httrack", lambda: cz.web_downloader("example.com", "sitio")),
        ]
        for name, call in cases:
            with self.subTest(tool=name), \
                 mock.patch.object(cz.shutil, "which", return_value=None), \
                 mock.patch.object(cz, "find_binary", return_value=None), \
                 mock.patch.object(cz.subprocess, "run") as run:
                ok, out = self.capture(call)
                self.assertFalse(ok)
                run.assert_not_called()
                self.assertIn("no esta instalado", out)
                self.assertIn("Instalalo con", out)
                self.assertIn(name, out)
                self.assertNotIn("[OK]", out)

    def test_find_binary_none(self):
        with mock.patch.object(cz.shutil, "which", return_value=None), \
             mock.patch.object(cz.sys, "executable", "/ruta/inexistente/python"):
            self.assertIsNone(cz.find_binary("sherlock"))

    def test_failure_does_not_report_ok(self):
        cases = [
            ("sherlock", lambda: cz.username_search("sherlock", "usuario")),
            ("maigret", lambda: cz.username_search("maigret", "usuario")),
            ("holehe", lambda: cz.holehe_lookup("user@example.com")),
            ("httrack", lambda: cz.web_downloader("example.com", "sitio")),
        ]
        for name, call in cases:
            with self.subTest(tool=name), \
                 mock.patch.object(cz, "find_binary", return_value=f"/usr/bin/{name}"), \
                 mock.patch.object(cz.subprocess, "run",
                                   return_value=subprocess.CompletedProcess([], 1)) as run:
                ok, out = self.capture(call)
                self.assertFalse(ok)
                self.assertNotIn("[OK]", out)
                self.assertIn("error", out)
                cmd = run.call_args.args[0]
                self.assertIsInstance(cmd, list)
                self.assertFalse(run.call_args.kwargs.get("shell", False))

    def test_success_reports_ok_and_uses_results_dir(self):
        with mock.patch.object(cz, "find_binary", return_value="/usr/bin/sherlock"), \
             mock.patch.object(cz.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0)) as run:
            ok, out = self.capture(cz.username_search, "sherlock", "usuario; rm -rf /")
        self.assertTrue(ok)
        self.assertIn("[OK]", out)
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[1], "usuario; rm -rf /")  # argumento literal, sin shell
        self.assertIn(str(self.results / "sherlock"), cmd)
        self.assertTrue((self.results / "sherlock").is_dir())

    def test_maigret_output_dir(self):
        with mock.patch.object(cz, "find_binary", return_value="/usr/bin/maigret"), \
             mock.patch.object(cz.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0)) as run:
            ok, _ = self.capture(cz.username_search, "maigret", "usuario")
        self.assertTrue(ok)
        self.assertIn(str(self.results / "maigret"), run.call_args.args[0])

    def test_holehe_runs_in_results_dir_and_saves(self):
        completed = subprocess.CompletedProcess([], 0, stdout="[+] example.com\n", stderr="")
        with mock.patch.object(cz, "find_binary", return_value="/usr/bin/holehe"), \
             mock.patch.object(cz.subprocess, "run", return_value=completed) as run:
            ok, out = self.capture(cz.holehe_lookup, "user@example.com")
        self.assertTrue(ok)
        self.assertIn("[OK]", out)
        self.assertIn("[+] example.com", out)
        self.assertEqual(run.call_args.kwargs.get("cwd"), str(self.results / "holehe"))
        self.assertNotIn("-C", run.call_args.args[0])
        saved = list((self.results / "holehe").glob("*.txt"))
        self.assertEqual(len(saved), 1)
        self.assertIn("[+] example.com", saved[0].read_text(encoding="utf-8"))

    def test_holehe_failure_not_saved(self):
        completed = subprocess.CompletedProcess([], 2, stdout="", stderr="boom")
        with mock.patch.object(cz, "find_binary", return_value="/usr/bin/holehe"), \
             mock.patch.object(cz.subprocess, "run", return_value=completed):
            ok, out = self.capture(cz.holehe_lookup, "user@example.com")
        self.assertFalse(ok)
        self.assertNotIn("[OK]", out)
        self.assertEqual(list((self.results / "holehe").glob("*.txt")), [])

    def test_holehe_invalid_email(self):
        with mock.patch.object(cz.subprocess, "run") as run:
            ok, out = self.capture(cz.holehe_lookup, "sin-arroba")
        self.assertFalse(ok)
        run.assert_not_called()

    def test_httrack_success_and_folder_sanitized(self):
        with mock.patch.object(cz, "find_binary", return_value="/usr/bin/httrack"), \
             mock.patch.object(cz.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0)) as run:
            ok, out = self.capture(cz.web_downloader, "example.com", "../../fuera")
        self.assertTrue(ok)
        self.assertIn("[OK]", out)
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[1], "https://example.com")
        out_path = Path(cmd[cmd.index("-O") + 1])
        self.assertEqual(out_path.parent, self.results / "websites")
        self.assertNotIn("..", out_path.name)


class TestPlaceholdersAndTikTok(BaseCase):
    def test_whatsapp_pending(self):
        _, out = self.capture(cz.whatsapp_osint, "+12025550123")
        self.assertIn("En desarrollo / pendiente", out)

    def test_telegram_pending(self):
        _, out = self.capture(cz.telegram_osint, "usuario")
        self.assertIn("En desarrollo / pendiente", out)

    def test_tiktok_saves_note(self):
        path, out = self.capture(cz.tiktok_osint, "@mi.usuario")
        self.assertIsNotNone(path)
        self.assertEqual(Path(path).parent, self.results / "tiktok")
        self.assertIn("https://www.tiktok.com/@mi.usuario", Path(path).read_text(encoding="utf-8"))

    def test_tiktok_sanitizes_username(self):
        path, _ = self.capture(cz.tiktok_osint, "../../etc")
        self.assertIsNone(path)
        path, _ = self.capture(cz.tiktok_osint, "user/../x")
        self.assertIsNone(path)

    def test_sanitize_filename(self):
        self.assertEqual(cz.sanitize_filename("../../etc/passwd"), "etc_passwd")
        self.assertEqual(cz.sanitize_filename(""), "resultado")
        self.assertEqual(cz.sanitize_filename(".."), "resultado")
        self.assertEqual(cz.sanitize_filename("+12025550123"), "+12025550123")


class TestProxies(BaseCase):
    def test_missing_proxies_file(self):
        self.assertEqual(cz.load_proxies(Path(self._tmp.name) / "no_existe.txt"), [])

    def test_load_proxies(self):
        f = Path(self._tmp.name) / "proxies.txt"
        f.write_text("# comentario\nhttp://a:1\n\nhttp://b:2\n", encoding="utf-8")
        self.assertEqual(cz.load_proxies(f), ["http://a:1", "http://b:2"])


class TestNoImportSideEffects(unittest.TestCase):
    def test_import_does_not_create_results(self):
        tmp = tempfile.mkdtemp()
        env = dict(os.environ, CAZADOR_RESULTS_DIR=str(Path(tmp) / "res"))
        p = subprocess.run([sys.executable, "-c", "import cazadorrecon"], cwd=tmp,
                           env=dict(env, PYTHONPATH=str(REPO_DIR)), capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(os.listdir(tmp), [])


if __name__ == "__main__":
    unittest.main()
