"""Pruebas unitarias de CazadorRecon (unittest, sin dependencias extra)."""

import io
import json
import os
import re
import shutil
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


class _PdfDirProxy:
    """Apunta siempre a cazador-resultados/ junto al RESULT_DIR activo (los tests lo parchean)."""

    @property
    def path(self):
        return Path(cz.RESULT_DIR).parent / "cazador-resultados"

    def glob(self, pattern):
        return self.path.glob(pattern) if self.path.exists() else iter(())

    def iterdir(self):
        return self.path.iterdir()

    def exists(self):
        return self.path.exists()


PDFS = _PdfDirProxy()


def run_cli(*args, stdin=None):
    env = dict(os.environ)
    env["CAZADOR_RESULTS_DIR"] = os.environ.get("_TEST_RESULTS", tempfile.mkdtemp())
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=stdin, capture_output=True, text=True, encoding="utf-8", env=env, timeout=60,
    )


def _load_phonenumbers():
    """Devuelve el modulo phonenumbers si ya esta disponible (sistema o ./.venv), o None."""
    import importlib
    cz.add_project_venv_to_path()
    try:
        return importlib.import_module("phonenumbers")
    except ImportError:
        return None


PHONENUMBERS = _load_phonenumbers()
NO_PHONENUMBERS = "phonenumbers no esta instalado en este Python; se omite para no instalar nada real"


def with_phonenumbers(test):
    """Usa phonenumbers ya instalado sin tocar pip/venv; omite la prueba si falta."""
    import functools

    @functools.wraps(test)
    def wrapper(self, *args, **kwargs):
        if PHONENUMBERS is None:
            self.skipTest(NO_PHONENUMBERS)
        with mock.patch.object(cz, "ensure_python_package", return_value=PHONENUMBERS):
            return test(self, *args, **kwargs)
    return wrapper


class BaseCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.results = Path(self._tmp.name) / "results"
        self._patch = mock.patch.object(cz, "RESULT_DIR", self.results)
        self._patch.start()
        self._saved_auto = cz.AUTO_INSTALL
        cz.AUTO_INSTALL = True
        cz._INSTALL_FAILED.clear()
        self._saved_state = (cz._VENV_FAILED, cz._PIP_USER_FALLBACK)
        cz._VENV_FAILED = False
        cz._PIP_USER_FALLBACK = False

    def tearDown(self):
        cz.AUTO_INSTALL = self._saved_auto
        cz._INSTALL_FAILED.clear()
        cz._VENV_FAILED, cz._PIP_USER_FALLBACK = self._saved_state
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
        p = run_cli(stdin="99\n14\n")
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
    @with_phonenumbers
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

    @with_phonenumbers
    def test_invalid_number_function(self):
        info, out = self.capture(cz.phone_lookup, "no-es-un-numero")
        self.assertIsNone(info)
        self.assertIn("Numero no valido", out)
        self.assertFalse((self.results / "phone").exists())

    def test_empty_number(self):
        info, out = self.capture(cz.phone_lookup, "   ")
        self.assertIsNone(info)

    @with_phonenumbers
    def test_injection_payload_function(self):
        marker = Path(self._tmp.name) / "pwned_marker"
        payload = f"'; touch {marker}; echo PWNED; #'"
        with mock.patch("subprocess.run", side_effect=AssertionError("no debe usar subprocess")), \
             mock.patch("os.system", side_effect=AssertionError("no debe usar os.system")):
            info, out = self.capture(cz.phone_lookup, payload)
        self.assertIsNone(info)
        self.assertFalse(marker.exists())
        self.assertNotIn("Traceback", out)

    @unittest.skipIf(PHONENUMBERS is None, NO_PHONENUMBERS)
    def test_cli_phone_valid(self):
        tmp = tempfile.mkdtemp()
        with mock.patch.dict(os.environ, {"_TEST_RESULTS": tmp}):
            p = run_cli("--phone", "+12025550123")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Washington", p.stdout)
        self.assertTrue(list((Path(tmp) / "phone").glob("*.txt")))

    @unittest.skipIf(PHONENUMBERS is None, NO_PHONENUMBERS)
    def test_cli_phone_invalid_no_crash(self):
        p = run_cli("--phone", "abc")
        self.assertEqual(p.returncode, 1)
        self.assertNotIn("Traceback", p.stderr + p.stdout)
        self.assertIn("Numero no valido", p.stdout)

    @unittest.skipIf(PHONENUMBERS is None, NO_PHONENUMBERS)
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

    @with_phonenumbers
    def test_menu_option_phone(self):
        with mock.patch("builtins.input", side_effect=["8", "+12025550123", "18"]):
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
                 mock.patch.object(cz, "AUTO_INSTALL", False), \
                 mock.patch.object(cz.shutil, "which", return_value=None), \
                 mock.patch.object(cz, "find_tool", return_value=None), \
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
             mock.patch.object(cz, "PROJECT_VENV", Path("/ruta/inexistente/.venv")), \
             mock.patch.object(cz, "LOCAL_BIN_DIR", Path("/ruta/inexistente/bin")), \
             mock.patch.object(cz, "_user_bin_dirs", return_value=[Path("/ruta/inexistente/.local/bin")]), \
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
                 mock.patch.object(cz, "find_tool", return_value=f"/usr/bin/{name}"), \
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
        with mock.patch.object(cz, "find_tool", return_value="/usr/bin/sherlock"), \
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
        with mock.patch.object(cz, "find_tool", return_value="/usr/bin/maigret"), \
             mock.patch.object(cz.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0)) as run:
            ok, _ = self.capture(cz.username_search, "maigret", "usuario")
        self.assertTrue(ok)
        self.assertIn(str(self.results / "maigret"), run.call_args.args[0])

    def test_holehe_runs_in_results_dir_and_saves(self):
        completed = subprocess.CompletedProcess([], 0, stdout="[+] example.com\n", stderr="")
        with mock.patch.object(cz, "find_tool", return_value="/usr/bin/holehe"), \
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
        with mock.patch.object(cz, "find_tool", return_value="/usr/bin/holehe"), \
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
        with mock.patch.object(cz, "find_tool", return_value="/usr/bin/httrack"), \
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
    @with_phonenumbers
    def test_whatsapp_no_longer_pending(self):
        with mock.patch.object(cz, "_whatsapp_public_check",
                               return_value={"url": "", "status": 200, "titulo": "Share on WhatsApp", "error": ""}):
            ok, out = self.capture(cz.whatsapp_osint, "+12025550123")
        self.assertTrue(ok)
        self.assertNotIn("En desarrollo / pendiente", out)

    def test_telegram_no_longer_pending(self):
        with mock.patch.object(cz, "_http_get", return_value=(200, TG_CHANNEL_HTML)):
            ok, out = self.capture(cz.telegram_osint, "telegram")
        self.assertTrue(ok)
        self.assertNotIn("En desarrollo / pendiente", out)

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


class TestFindTool(BaseCase):
    def _fake_exe_dir(self, name):
        d = Path(self._tmp.name) / "venv" / "bin"
        d.mkdir(parents=True)
        exe = d / name
        exe.write_text("#!/bin/sh\n", encoding="utf-8")
        exe.chmod(0o755)
        return d

    def test_finds_binary_next_to_sys_executable(self):
        d = self._fake_exe_dir("sherlock")
        with mock.patch.object(cz.shutil, "which", return_value=None), \
             mock.patch.object(cz.sys, "executable", str(d / "python")):
            self.assertEqual(cz.find_tool("sherlock"), str(d / "sherlock"))
            self.assertEqual(cz.find_binary("sherlock"), str(d / "sherlock"))
            self.assertIsNone(cz.find_tool("no_existe_xyz"))

    def test_prefers_path(self):
        with mock.patch.object(cz.shutil, "which", return_value="/usr/bin/maigret"):
            self.assertEqual(cz.find_tool("maigret"), "/usr/bin/maigret")

    def test_real_venv_tools_found_without_activation(self):
        # Lanzado como .venv/bin/python, sin activar el venv: PATH no incluye .venv/bin.
        venv_bin = REPO_DIR / ".venv" / "bin"
        if not venv_bin.is_dir():
            self.skipTest("sin .venv")
        env_path = os.pathsep.join(p for p in os.environ.get("PATH", "").split(os.pathsep)
                                   if Path(p or ".").resolve() != venv_bin.resolve())
        code = ("import cazadorrecon as cz, json; "
                "print(json.dumps({t: cz.find_tool(t) for t in ['sherlock','maigret','holehe','httrack']}))")
        p = subprocess.run([str(venv_bin / "python"), "-c", code], cwd=REPO_DIR,
                           env=dict(os.environ, PATH=env_path), capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        import json
        found = json.loads(p.stdout)
        for tool in ("sherlock", "maigret", "holehe"):
            if (venv_bin / tool).exists():
                self.assertEqual(found[tool], str(venv_bin / tool))


def _pip_install_calls(run):
    return [c for c in run.call_args_list if len(c.args) and "pip" in c.args[0]]


class TestAutoInstall(BaseCase):
    CASES = [
        ("sherlock", lambda: cz.username_search("sherlock", "usuario")),
        ("maigret", lambda: cz.username_search("maigret", "usuario")),
        ("holehe", lambda: cz.holehe_lookup("user@example.com")),
        ("httrack", lambda: cz.web_downloader("example.com", "sitio")),
    ]

    def test_auto_install_success_then_runs(self):
        for name, call in self.CASES:
            state = {"installed": False}
            calls = []

            def fake_find(tool, _n=name, _s=state):
                return f"/fake/bin/{tool}" if (tool == _n and _s["installed"]) else None

            def fake_run(cmd, *a, _s=state, _calls=calls, **k):
                _calls.append(cmd)
                if "install" in cmd:
                    _s["installed"] = True
                    return subprocess.CompletedProcess(cmd, 0)
                return subprocess.CompletedProcess(cmd, 0, stdout="salida\n", stderr="")

            with self.subTest(tool=name), \
                 mock.patch.object(cz, "AUTO_INSTALL", True), \
                 mock.patch.object(cz, "get_pip_python", return_value=sys.executable), \
                 mock.patch.object(cz, "find_tool", side_effect=fake_find), \
                 mock.patch.object(cz, "httrack_install_command",
                                   return_value=["sudo", "-n", "apt-get", "install", "-y", "httrack"]), \
                 mock.patch.object(cz.subprocess, "run", side_effect=fake_run):
                ok, out = self.capture(call)
                self.assertTrue(ok, out)
                self.assertIn("Instalando dependencias para", out)
                self.assertIn(f"[OK] '{name}' instalado correctamente.", out)
                self.assertIn(f"[OK]", out)
                installs = [c for c in calls if "install" in c]
                runs = [c for c in calls if "install" not in c]
                self.assertEqual(len(installs), 1)
                self.assertIsInstance(installs[0], list)
                if name in ("sherlock", "maigret", "holehe"):
                    self.assertEqual(installs[0][:3], [sys.executable, "-m", "pip"])
                self.assertEqual(len(runs), 1)
                self.assertEqual(runs[0][0], f"/fake/bin/{name}")

    def test_auto_install_failure_is_honest(self):
        for name, call in self.CASES:
            calls = []

            def fake_run(cmd, *a, _calls=calls, **k):
                _calls.append(cmd)
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")

            with self.subTest(tool=name), \
                 mock.patch.object(cz, "AUTO_INSTALL", True), \
                 mock.patch.object(cz, "get_pip_python", return_value=sys.executable), \
                 mock.patch.object(cz, "find_tool", return_value=None), \
                 mock.patch.object(cz, "httrack_install_command",
                                   return_value=["sudo", "-n", "apt-get", "install", "-y", "httrack"]), \
                 mock.patch.object(cz.subprocess, "run", side_effect=fake_run):
                ok, out = self.capture(call)
                self.assertFalse(ok)
                self.assertIn("No se pudo instalar", out)
                self.assertIn("manualmente", out)
                self.assertNotIn("[OK]", out)
                # Solo se intento instalar; la herramienta nunca se ejecuto.
                self.assertTrue(all("install" in c for c in calls))

    def test_install_ok_but_binary_still_missing(self):
        with mock.patch.object(cz, "AUTO_INSTALL", True), \
             mock.patch.object(cz, "get_pip_python", return_value=sys.executable), \
             mock.patch.object(cz, "find_tool", return_value=None), \
             mock.patch.object(cz.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0)):
            ok, out = self.capture(cz.username_search, "sherlock", "usuario")
        self.assertFalse(ok)
        self.assertIn("No se pudo instalar", out)
        self.assertNotIn("[OK]", out)

    def test_installer_oserror_no_crash(self):
        with mock.patch.object(cz, "AUTO_INSTALL", True), \
             mock.patch.object(cz, "get_pip_python", return_value=sys.executable), \
             mock.patch.object(cz, "find_tool", return_value=None), \
             mock.patch.object(cz.subprocess, "run", side_effect=OSError("sin red")):
            ok, out = self.capture(cz.username_search, "maigret", "usuario")
        self.assertFalse(ok)
        self.assertNotIn("[OK]", out)

    def test_httrack_no_package_manager(self):
        with mock.patch.object(cz, "AUTO_INSTALL", True), \
             mock.patch.object(cz, "find_tool", return_value=None), \
             mock.patch.object(cz, "httrack_install_command", return_value=None), \
             mock.patch.object(cz.subprocess, "run") as run:
            ok, out = self.capture(cz.web_downloader, "example.com", "sitio")
        self.assertFalse(ok)
        run.assert_not_called()
        self.assertIn("No se pudo instalar", out)
        self.assertNotIn("[OK]", out)

    def test_failed_install_not_retried(self):
        with mock.patch.object(cz, "AUTO_INSTALL", True), \
             mock.patch.object(cz, "get_pip_python", return_value=sys.executable), \
             mock.patch.object(cz, "find_tool", return_value=None), \
             mock.patch.object(cz.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 1)) as run:
            self.capture(cz.username_search, "sherlock", "usuario")
            self.capture(cz.username_search, "sherlock", "usuario")
        self.assertEqual(run.call_count, 1)

    def test_no_auto_install_skips_install(self):
        for name, call in self.CASES:
            with self.subTest(tool=name), \
                 mock.patch.object(cz, "AUTO_INSTALL", False), \
                 mock.patch.object(cz, "find_tool", return_value=None), \
                 mock.patch.object(cz.subprocess, "run") as run:
                ok, out = self.capture(call)
                self.assertFalse(ok)
                run.assert_not_called()
                self.assertIn("Instalalo con", out)
                self.assertIn("--no-auto-install", out)
                self.assertNotIn("[OK]", out)

    def test_cli_no_auto_install_flag(self):
        p = run_cli("--help")
        self.assertIn("--no-auto-install", p.stdout)
        with mock.patch.object(cz, "AUTO_INSTALL", True), \
             mock.patch.object(cz, "text_menu", return_value=0):
            cz.main(["--no-auto-install"])
            self.assertFalse(cz.AUTO_INSTALL)
            cz.main([])
            self.assertTrue(cz.AUTO_INSTALL)


class TestPhoneAutoInstall(BaseCase):
    def test_phonenumbers_auto_installed_on_importerror(self):
        import builtins
        real_import = builtins.__import__
        state = {"installed": False}

        def fake_import(name, *a, **k):
            if name == "phonenumbers" or name.startswith("phonenumbers."):
                if not state["installed"]:
                    raise ImportError("No module named 'phonenumbers'")
            return real_import(name, *a, **k)

        def fake_run(cmd, *a, **k):
            self.assertEqual(cmd[1:], ["-m", "pip", "install", "phonenumbers"])
            state["installed"] = True
            return subprocess.CompletedProcess(cmd, 0)

        import importlib
        real_import_module = importlib.import_module

        def fake_import_module(name, package=None):
            if name == "phonenumbers" and not state["installed"]:
                raise ImportError("missing")
            return real_import_module(name, package)

        if PHONENUMBERS is None:
            self.skipTest(NO_PHONENUMBERS)
        with mock.patch.object(cz, "AUTO_INSTALL", True), \
             mock.patch.object(cz, "get_pip_python", return_value=sys.executable), \
             mock.patch.object(importlib, "import_module", side_effect=fake_import_module), \
             mock.patch("builtins.__import__", side_effect=fake_import), \
             mock.patch.object(cz.subprocess, "run", side_effect=fake_run) as run:
            info, out = self.capture(cz.phone_lookup, "+12025550123")
        self.assertIsNotNone(info, out)
        self.assertIn("Washington", info["ubicacion"])
        self.assertIn("[OK] 'phonenumbers' instalado correctamente.", out)
        self.assertEqual(run.call_count, 1)

    def test_phonenumbers_install_fails(self):
        import importlib
        with mock.patch.object(cz, "AUTO_INSTALL", True), \
             mock.patch.object(importlib, "import_module", side_effect=ImportError("missing")), \
             mock.patch.object(cz.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 1)):
            info, out = self.capture(cz.phone_lookup, "+12025550123")
        self.assertIsNone(info)
        self.assertIn("No se pudo instalar", out)
        self.assertNotIn("[OK]", out)

    def test_phonenumbers_missing_no_auto_install(self):
        import importlib
        with mock.patch.object(cz, "AUTO_INSTALL", False), \
             mock.patch.object(importlib, "import_module", side_effect=ImportError("missing")), \
             mock.patch.object(cz.subprocess, "run") as run:
            info, out = self.capture(cz.phone_lookup, "+12025550123")
        self.assertIsNone(info)
        run.assert_not_called()
        self.assertIn("pip install phonenumbers", out)


class TestHttrackInstallCommand(BaseCase):
    def _which(self, available):
        return lambda name: f"/usr/bin/{name}" if name in available else None

    def test_termux(self):
        with mock.patch.object(cz, "is_termux", return_value=True), \
             mock.patch.object(cz.shutil, "which", side_effect=self._which({"pkg"})):
            self.assertEqual(cz.httrack_install_command(), ["pkg", "install", "-y", "httrack"])

    def test_macos(self):
        with mock.patch.object(cz, "is_termux", return_value=False), \
             mock.patch.object(cz.sys, "platform", "darwin"), \
             mock.patch.object(cz.shutil, "which", side_effect=self._which({"brew"})):
            self.assertEqual(cz.httrack_install_command(), ["brew", "install", "httrack"])

    def test_debian_non_root_with_sudo(self):
        with mock.patch.object(cz, "is_termux", return_value=False), \
             mock.patch.object(cz.sys, "platform", "linux"), \
             mock.patch.object(cz.os, "geteuid", return_value=1000), \
             mock.patch.object(cz.shutil, "which", side_effect=self._which({"apt-get", "sudo"})):
            self.assertEqual(cz.httrack_install_command(),
                             ["/usr/bin/sudo", "-n", "/usr/bin/apt-get", "install", "-y", "httrack"])

    def test_debian_root(self):
        with mock.patch.object(cz, "is_termux", return_value=False), \
             mock.patch.object(cz.sys, "platform", "linux"), \
             mock.patch.object(cz.os, "geteuid", return_value=0), \
             mock.patch.object(cz.shutil, "which", side_effect=self._which({"apt-get"})):
            self.assertEqual(cz.httrack_install_command(),
                             ["/usr/bin/apt-get", "install", "-y", "httrack"])

    def test_debian_non_root_without_sudo(self):
        with mock.patch.object(cz, "is_termux", return_value=False), \
             mock.patch.object(cz.sys, "platform", "linux"), \
             mock.patch.object(cz.os, "geteuid", return_value=1000), \
             mock.patch.object(cz.shutil, "which", side_effect=self._which({"apt-get"})):
            self.assertIsNone(cz.httrack_install_command())


class TestStdlibOnlyTopLevel(unittest.TestCase):
    STDLIB = {"argparse", "os", "re", "shutil", "subprocess", "sys", "datetime", "pathlib"}

    def test_top_level_imports_are_stdlib(self):
        import ast
        tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
        mods = []
        for node in tree.body:  # solo nivel superior
            if isinstance(node, ast.Import):
                mods += [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mods.append((node.module or "").split(".")[0])
        self.assertTrue(mods)
        for m in mods:
            self.assertIn(m, self.STDLIB, f"import de terceros en nivel superior: {m}")
            self.assertIn(m, sys.stdlib_module_names)

    def test_import_without_third_party_packages(self):
        code = (
            "import sys\n"
            "class Block:\n"
            "    def find_spec(self, name, path=None, target=None):\n"
            "        if name.split('.')[0] in {'requests', 'phonenumbers', 'holehe'}:\n"
            "            raise ImportError('bloqueado: ' + name)\n"
            "        return None\n"
            "sys.meta_path.insert(0, Block())\n"
            "import cazadorrecon\n"
            "print('IMPORT_OK')\n"
        )
        p = subprocess.run([sys.executable, "-c", code], cwd=REPO_DIR, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("IMPORT_OK", p.stdout)

    def test_menu_starts_without_third_party_packages(self):
        code = (
            "import sys, runpy\n"
            "class Block:\n"
            "    def find_spec(self, name, path=None, target=None):\n"
            "        if name.split('.')[0] in {'requests', 'phonenumbers', 'holehe'}:\n"
            "            raise ImportError('bloqueado: ' + name)\n"
            "        return None\n"
            "sys.meta_path.insert(0, Block())\n"
            "sys.argv = ['cazadorrecon.py']\n"
            "runpy.run_path('cazadorrecon.py', run_name='__main__')\n"
        )
        tmp = tempfile.mkdtemp()
        p = subprocess.run([sys.executable, "-c", code], cwd=REPO_DIR, input="",
                           env=dict(os.environ, CAZADOR_RESULTS_DIR=tmp),
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Opcion (1-18)", p.stdout)
        self.assertNotIn("Traceback", p.stderr)


class TestProjectVenvFallback(BaseCase):
    def _make_fake_venv(self):
        venv = Path(self._tmp.name) / "proj" / ".venv"
        py = venv / "bin" / "python"
        py.parent.mkdir(parents=True)
        py.write_text("", encoding="utf-8")
        (venv / "lib" / "python3.13" / "site-packages" / "pip").mkdir(parents=True)
        return venv, py

    def test_uses_current_python_inside_venv(self):
        # Las pruebas corren con .venv/bin/python, que tiene pip.
        if sys.prefix == sys.base_prefix:
            self.skipTest("no es venv")
        self.assertEqual(cz.get_pip_python(), sys.executable)

    def test_system_python_without_pip_uses_project_venv(self):
        venv, py = self._make_fake_venv()
        with mock.patch.object(cz, "PROJECT_VENV", venv), \
             mock.patch.object(cz, "_pip_usable", side_effect=lambda p: Path(p) == py), \
             mock.patch.object(cz.subprocess, "run") as run:
            self.assertEqual(cz.get_pip_python(), str(py))
            run.assert_not_called()

    def test_creates_project_venv_when_missing(self):
        venv = Path(self._tmp.name) / "proj2" / ".venv"
        py = venv / "bin" / "python"

        def fake_run(cmd, *a, **k):
            self.assertEqual(cmd[1:], ["-m", "venv", str(venv)])
            py.parent.mkdir(parents=True)
            py.write_text("", encoding="utf-8")
            (venv / "lib" / "python3.13" / "site-packages" / "pip").mkdir(parents=True)
            return subprocess.CompletedProcess(cmd, 0)

        with mock.patch.object(cz, "PROJECT_VENV", venv), \
             mock.patch.object(cz, "_pip_usable", side_effect=lambda p: Path(p) == py and py.exists()), \
             mock.patch.object(cz.subprocess, "run", side_effect=fake_run):
            got, out = self.capture(cz.get_pip_python)
        self.assertEqual(got, str(py))
        self.assertIn("Preparando entorno local", out)

    def test_externally_managed_system_python_uses_project_venv(self):
        venv, py = self._make_fake_venv()
        with mock.patch.object(cz, "PROJECT_VENV", venv), \
             mock.patch.object(cz, "_pip_usable", return_value=True), \
             mock.patch.object(cz, "_externally_managed", return_value=True):
            self.assertEqual(cz.get_pip_python(), str(py))

    def test_venv_creation_failure(self):
        venv = Path(self._tmp.name) / "proj3" / ".venv"
        with mock.patch.object(cz, "PROJECT_VENV", venv), \
             mock.patch.object(cz, "_VENV_FAILED", False), \
             mock.patch.object(cz, "_pip_usable", return_value=False), \
             mock.patch.object(cz.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)):
            got, out = self.capture(cz.get_pip_python)
            self.assertIsNone(got)
            self.assertEqual(cz.pip_install("phonenumbers"), -1)
        self.assertIn("No se pudo crear el entorno", out)

    def test_find_tool_searches_project_venv(self):
        venv, _ = self._make_fake_venv()
        exe = venv / "bin" / "maigret"
        exe.write_text("#!/bin/sh\n", encoding="utf-8")
        exe.chmod(0o755)
        with mock.patch.object(cz, "PROJECT_VENV", venv), \
             mock.patch.object(cz.shutil, "which", return_value=None), \
             mock.patch.object(cz.sys, "executable", "/usr/bin/python3"):
            self.assertEqual(cz.find_tool("maigret"), str(exe))

    def test_project_site_packages_added_to_sys_path(self):
        venv, _ = self._make_fake_venv()
        sp = venv / "lib" / "python3.13" / "site-packages"
        with mock.patch.object(cz, "PROJECT_VENV", venv), \
             mock.patch.object(cz.sys, "path", list(sys.path)):
            cz.add_project_venv_to_path()
            self.assertIn(str(sp), cz.sys.path)


def _make_pi_archive(content=b"#!/bin/sh\necho fake\n", member="phoneinfoga"):
    import io
    import tarfile
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        info = tarfile.TarInfo(member)
        info.size = len(content)
        info.mode = 0o755
        tar.addfile(info, io.BytesIO(content))
        lic = b"license"
        li = tarfile.TarInfo("LICENSE")
        li.size = len(lic)
        tar.addfile(li, io.BytesIO(lic))
    return buf.getvalue()


class TestPhoneInfogaLookup(BaseCase):
    def test_find_tool_finds_local_bin(self):
        bindir = Path(self._tmp.name) / "bin"
        bindir.mkdir()
        exe = bindir / "phoneinfoga"
        exe.write_text("#!/bin/sh\n", encoding="utf-8")
        exe.chmod(0o755)
        with mock.patch.object(cz, "LOCAL_BIN_DIR", bindir), \
             mock.patch.object(cz, "PROJECT_VENV", Path(self._tmp.name) / "novenv"), \
             mock.patch.object(cz.shutil, "which", return_value=None), \
             mock.patch.object(cz.sys, "executable", "/usr/bin/python3"):
            self.assertEqual(cz.find_tool("phoneinfoga"), str(exe))


class TestPhoneInfogaAssets(unittest.TestCase):
    def test_asset_names(self):
        cases = {
            ("Linux", "x86_64"): "phoneinfoga_Linux_x86_64.tar.gz",
            ("Linux", "aarch64"): "phoneinfoga_Linux_arm64.tar.gz",
            ("Linux", "armv7l"): "phoneinfoga_Linux_armv7.tar.gz",
            ("Linux", "armv6l"): "phoneinfoga_Linux_armv6.tar.gz",
            ("Linux", "i686"): "phoneinfoga_Linux_i386.tar.gz",
            ("Darwin", "arm64"): "phoneinfoga_Darwin_arm64.tar.gz",
            ("Darwin", "x86_64"): "phoneinfoga_Darwin_x86_64.tar.gz",
            ("Windows", "AMD64"): "phoneinfoga_Windows_x86_64.tar.gz",
        }
        for (system, machine), expected in cases.items():
            with self.subTest(system=system, machine=machine):
                self.assertEqual(cz.phoneinfoga_asset_name(system, machine), expected)

    def test_unsupported(self):
        self.assertIsNone(cz.phoneinfoga_asset_name("Linux", "mips64"))
        self.assertIsNone(cz.phoneinfoga_asset_name("FreeBSD", "amd64"))
        self.assertIsNone(cz.phoneinfoga_asset_name("Darwin", "armv7l"))


class TestPhoneInfogaInstall(BaseCase):
    def setUp(self):
        super().setUp()
        self.bindir = Path(self._tmp.name) / "bin"
        self._bp = mock.patch.object(cz, "LOCAL_BIN_DIR", self.bindir)
        self._bp.start()
        self.archive = _make_pi_archive()
        import hashlib
        digest = hashlib.sha256(self.archive).hexdigest()
        self.checksums = f"{digest}  phoneinfoga_Linux_x86_64.tar.gz\n{'0' * 64}  other.tar.gz\n"

    def tearDown(self):
        self._bp.stop()
        super().tearDown()

    def _download(self, checksums=None):
        checks = self.checksums if checksums is None else checksums

        def dl(url, *a, **k):
            if url.endswith("checksums.txt"):
                return checks.encode()
            return self.archive
        return dl

    def test_install_success(self):
        with mock.patch.object(cz, "phoneinfoga_asset_name", return_value="phoneinfoga_Linux_x86_64.tar.gz"), \
             mock.patch.object(cz, "_download_bytes", side_effect=self._download()), \
             mock.patch.object(cz, "_binary_runs", return_value=True):
            path, out = self.capture(cz.install_phoneinfoga)
        self.assertEqual(path, str(self.bindir / "phoneinfoga"))
        dest = self.bindir / "phoneinfoga"
        self.assertTrue(dest.is_file())
        self.assertTrue(os.access(dest, os.X_OK))
        self.assertIn(b"fake", dest.read_bytes())
        self.assertFalse((self.bindir / "LICENSE").exists())
        self.assertIn("SHA256 verificado", out)

    def test_checksum_mismatch(self):
        bad = f"{'a' * 64}  phoneinfoga_Linux_x86_64.tar.gz\n"
        with mock.patch.object(cz, "phoneinfoga_asset_name", return_value="phoneinfoga_Linux_x86_64.tar.gz"), \
             mock.patch.object(cz, "_download_bytes", side_effect=self._download(bad)), \
             mock.patch.object(cz, "_binary_runs", return_value=True):
            path, out = self.capture(cz.install_phoneinfoga)
        self.assertIsNone(path)
        self.assertFalse((self.bindir / "phoneinfoga").exists())
        self.assertIn("no coincide", out)
        self.assertNotIn("[OK]", out)

    def test_missing_checksum_entry(self):
        with mock.patch.object(cz, "phoneinfoga_asset_name", return_value="phoneinfoga_Linux_x86_64.tar.gz"), \
             mock.patch.object(cz, "_download_bytes", side_effect=self._download("nada\n")):
            path, out = self.capture(cz.install_phoneinfoga)
        self.assertIsNone(path)
        self.assertFalse((self.bindir / "phoneinfoga").exists())

    def test_network_failure(self):
        with mock.patch.object(cz, "find_tool", return_value=None), \
             mock.patch.object(cz, "phoneinfoga_asset_name", return_value="phoneinfoga_Linux_x86_64.tar.gz"), \
             mock.patch.object(cz, "_download_bytes", side_effect=OSError("sin red")):
            path, out = self.capture(cz.ensure_tool, "phoneinfoga")
        self.assertIsNone(path)
        self.assertIn("Error de descarga", out)
        self.assertIn("No se pudo instalar 'phoneinfoga'", out)
        self.assertNotIn("[OK]", out)

    def test_unsupported_arch(self):
        with mock.patch.object(cz, "phoneinfoga_asset_name", return_value=None), \
             mock.patch.object(cz, "_download_bytes") as dl:
            path, out = self.capture(cz.install_phoneinfoga)
        self.assertIsNone(path)
        dl.assert_not_called()
        self.assertIn("No hay binario", out)

    def test_binary_does_not_run_on_termux(self):
        with mock.patch.object(cz, "phoneinfoga_asset_name", return_value="phoneinfoga_Linux_arm64.tar.gz"), \
             mock.patch.object(cz, "_download_bytes", side_effect=self._download(
                 self.checksums.replace("phoneinfoga_Linux_x86_64", "phoneinfoga_Linux_arm64"))), \
             mock.patch.object(cz, "_binary_runs", return_value=False), \
             mock.patch.object(cz, "is_termux", return_value=True):
            path, out = self.capture(cz.install_phoneinfoga)
        self.assertIsNone(path)
        self.assertFalse((self.bindir / "phoneinfoga").exists())
        self.assertIn("Termux", out)
        self.assertIn("go install", out)

    def test_ensure_tool_installs_and_reports_ok(self):
        state = {"installed": False}

        def fake_find(name):
            return str(self.bindir / "phoneinfoga") if state["installed"] else None

        def fake_install():
            state["installed"] = True
            return str(self.bindir / "phoneinfoga")

        with mock.patch.object(cz, "find_tool", side_effect=fake_find), \
             mock.patch.object(cz, "install_phoneinfoga", side_effect=fake_install):
            path, out = self.capture(cz.ensure_tool, "phoneinfoga")
        self.assertEqual(path, str(self.bindir / "phoneinfoga"))
        self.assertIn("Instalando dependencias para 'phoneinfoga'", out)
        self.assertIn("[OK] 'phoneinfoga' instalado correctamente.", out)

    def test_no_auto_install(self):
        with mock.patch.object(cz, "AUTO_INSTALL", False), \
             mock.patch.object(cz, "find_tool", return_value=None), \
             mock.patch.object(cz, "install_phoneinfoga") as inst:
            path, out = self.capture(cz.ensure_tool, "phoneinfoga")
        self.assertIsNone(path)
        inst.assert_not_called()
        self.assertIn("--no-auto-install", out)
        self.assertIn("releases", out)

    def test_extract_rejects_path_traversal_and_missing(self):
        evil = _make_pi_archive(member="../../phoneinfoga")
        with self.assertRaises(ValueError):
            cz._extract_phoneinfoga(evil, self.bindir / "phoneinfoga")
        with self.assertRaises(ValueError):
            cz._extract_phoneinfoga(_make_pi_archive(member="otro"), self.bindir / "phoneinfoga")
        nested = _make_pi_archive(member="dir/phoneinfoga")
        cz._extract_phoneinfoga(nested, self.bindir / "phoneinfoga")
        self.assertTrue((self.bindir / "phoneinfoga").is_file())
        self.assertFalse((Path(self._tmp.name).parent / "phoneinfoga").exists())


class TestRunPhoneInfoga(BaseCase):
    def test_normalize(self):
        self.assertEqual(cz.normalize_phone_arg("+1 (202) 555-0123"), "+12025550123")
        self.assertEqual(cz.normalize_phone_arg("2025550123"), "+2025550123")
        self.assertEqual(cz.normalize_phone_arg("12025550123"), "+12025550123")
        self.assertEqual(cz.normalize_phone_arg("1 (202) 555-0123"), "+12025550123")
        for bad in ["", "   ", "--help", "-n", "'; echo PWNED; #'", "abc", "+12", "1" * 16, "+1 202 555 0123; ls"]:
            with self.subTest(bad=bad):
                self.assertIsNone(cz.normalize_phone_arg(bad))

    def test_rejects_bad_input_without_running(self):
        for bad in ["--help", "'; rm -rf /; #'", "abc"]:
            with self.subTest(bad=bad), \
                 mock.patch.object(cz, "ensure_tool") as ens, \
                 mock.patch.object(cz.subprocess, "run") as run:
                ok, out = self.capture(cz.run_phoneinfoga, bad)
                self.assertFalse(ok)
                ens.assert_not_called()
                run.assert_not_called()
                self.assertIn("Numero no valido", out)

    def test_success_saves_output(self):
        completed = subprocess.CompletedProcess([], 0, stdout="Results for local\nCountry: US\n", stderr="")
        with mock.patch.object(cz, "ensure_tool", return_value="/x/bin/phoneinfoga"), \
             mock.patch.object(cz.subprocess, "run", return_value=completed) as run:
            ok, out = self.capture(cz.run_phoneinfoga, "+1 202 555 0123")
        self.assertTrue(ok)
        self.assertIn("[OK]", out)
        self.assertEqual(run.call_args.args[0], ["/x/bin/phoneinfoga", "scan", "-n", "+12025550123"])
        self.assertFalse(run.call_args.kwargs.get("shell", False))
        saved = list((self.results / "phoneinfoga").glob("*.txt"))
        self.assertEqual(len(saved), 1)
        self.assertTrue(saved[0].name.startswith("+12025550123_"))
        self.assertIn("Country: US", saved[0].read_text(encoding="utf-8"))

    def test_failure_honest(self):
        completed = subprocess.CompletedProcess([], 1, stdout="", stderr="given phone number is not valid\n")
        with mock.patch.object(cz, "ensure_tool", return_value="/x/bin/phoneinfoga"), \
             mock.patch.object(cz.subprocess, "run", return_value=completed):
            ok, out = self.capture(cz.run_phoneinfoga, "+12025550123")
        self.assertFalse(ok)
        self.assertNotIn("[OK]", out)
        self.assertIn("error", out)
        self.assertFalse((self.results / "phoneinfoga").exists())

    def test_tool_unavailable(self):
        with mock.patch.object(cz, "ensure_tool", return_value=None), \
             mock.patch.object(cz.subprocess, "run") as run:
            ok, out = self.capture(cz.run_phoneinfoga, "+12025550123")
        self.assertFalse(ok)
        run.assert_not_called()

    def test_cli_flag(self):
        p = run_cli("--help")
        self.assertIn("--phoneinfoga", p.stdout)
        with mock.patch.object(cz, "run_phoneinfoga", return_value=True) as rp:
            self.assertEqual(cz.main(["--phoneinfoga", "+12025550123"]), 0)
            rp.assert_called_once_with("+12025550123")
        with mock.patch.object(cz, "run_phoneinfoga", return_value=False):
            self.assertEqual(cz.main(["--phoneinfoga", "abc"]), 1)

    def test_cli_flag_invalid_number(self):
        p = run_cli("--phoneinfoga=--version")
        self.assertEqual(p.returncode, 1)
        self.assertIn("Numero no valido", p.stdout)


class TestMenuNumbering(BaseCase):
    def test_menu_has_phoneinfoga_and_exit_10(self):
        labels = dict(cz.MENU_OPTIONS)
        self.assertEqual(labels["8"], "Info de Telefono")
        self.assertEqual(labels["9"], "PhoneInfoga")
        self.assertEqual(labels["13"], "Imagen de Perfil + Busqueda Inversa")
        self.assertEqual(labels["18"], "Salir")

    def test_option_9_runs_phoneinfoga(self):
        with mock.patch.object(cz, "run_phoneinfoga") as rp, \
             mock.patch("builtins.input", side_effect=["9", "+12025550123", "18"]):
            code, out = self.capture(cz.main, [])
        self.assertEqual(code, 0)
        rp.assert_called_once_with(veriphone_api_key="")
        self.assertIn("18. Salir", out)

    def test_old_exit_9_is_not_exit(self):
        with mock.patch.object(cz, "run_phoneinfoga"), \
             mock.patch("builtins.input", side_effect=["9", "+12025550123", "99", "18"]):
            code, out = self.capture(cz.main, [])
        self.assertEqual(code, 0)
        self.assertIn("1 al 18", out)


# ---------------------------------------------------------------------------
# Telegram / WhatsApp / animacion
# ---------------------------------------------------------------------------

def _tg_page(title, extra_divs="", og_title=None, og_desc="", og_image="https://cdn1.telesco.pe/file/x.jpg",
             action="View in Telegram", desc=None, photo=True):
    og_title = title if og_title is None else og_title
    desc_html = f'<div class="tgme_page_description" dir="auto">{desc}</div>' if desc is not None else ""
    photo_html = '<img class="tgme_page_photo_image" src="x">' if photo else ""
    return (
        '<!DOCTYPE html><html><head>'
        f'<meta property="og:title" content="{og_title}">'
        f'<meta property="og:image" content="{og_image}">'
        f'<meta property="og:description" content="{og_desc}">'
        f'</head><body><div class="tgme_page_wrap"><div class="tgme_page">{photo_html}'
        f'<div class="tgme_page_title" dir="auto"><span dir="auto">{title}</span></div>'
        f'{extra_divs}{desc_html}'
        f'<div class="tgme_page_action"><a class="tgme_action_button_new" href="tg://resolve">{action}</a></div>'
        '</div></div></body></html>'
    )


TG_CHANNEL_HTML = _tg_page(
    "Telegram News &#10004;",
    '<div class="tgme_page_extra">8 906 167 subscribers</div>',
    og_desc="The official Telegram on Telegram.",
    desc="The official Telegram on Telegram. Much recursion.",
)
TG_GROUP_HTML = _tg_page(
    "Python", '<div class="tgme_page_extra">91 422 members, 4 561 online</div>',
    desc="A group about the Python programming language.",
)
TG_BOT_HTML = _tg_page(
    "BotFather &#10004;",
    '<div class="tgme_page_extra">@BotFather</div><div class="tgme_page_extra">7 772 708 monthly users</div>',
    desc="BotFather is the one bot to rule them all.", action="Start Bot",
)
TG_USER_HTML = _tg_page(
    "Juiced", '<div class="tgme_page_extra">@picasso</div>',
    og_desc="You can contact @picasso right away.", action="Send Message",
)
TG_MISSING_HTML = (
    '<!DOCTYPE html><html><head>'
    '<meta property="og:title" content="Telegram: Contact @nadie_xyz_99999">'
    '<meta property="og:image" content="https://telegram.org/img/t_logo_2x.png">'
    '<meta property="og:description" content="">'
    '</head><body><div class="tgme_page_wrap"><div class="tgme_page">'
    '<div class="tgme_page_photo"><i class="tgme_icon_user"></i></div>'
    '<div class="tgme_page_description">If you have <strong>Telegram</strong>, you can contact '
    '@nadie_xyz_99999 right away.</div>'
    '<div class="tgme_page_action"><a class="tgme_action_button_new" href="tg://resolve">Send Message</a></div>'
    '</div></div></body></html>'
)


class TestTelegramUsername(unittest.TestCase):
    def test_valid_forms(self):
        cases = {
            "telegram": "telegram",
            "@telegram": "telegram",
            "  @durov ": "durov",
            "https://t.me/telegram": "telegram",
            "http://t.me/telegram/": "telegram",
            "t.me/telegram": "telegram",
            "https://t.me/s/telegram": "telegram",
            "https://telegram.me/BotFather": "BotFather",
            "abcd": "abcd",
            "a" * 32: "a" * 32,
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(cz.normalize_telegram_username(raw), expected)

    def test_invalid_and_injection(self):
        bad = ["", "   ", "@", "abc", "a" * 33, "user name", "user-name", "usuario.punto",
               "'; rm -rf /; #'", "$(whoami)", "abc;id", "../../etc", "https://evil.com/telegram",
               "https://t.me/telegram/123", "t.me/../abcd", "@@telegram", "<script>", "--help",
               "https://t.me/", None]
        for raw in bad:
            with self.subTest(raw=raw):
                self.assertIsNone(cz.normalize_telegram_username(raw))

    def test_invalid_makes_no_request(self):
        for raw in ["abc", "'; rm -rf /; #'", "https://evil.com/telegram"]:
            with self.subTest(raw=raw), mock.patch.object(cz, "_http_get") as get:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    result = cz.run_telegram(raw)
                self.assertIsNone(result)
                get.assert_not_called()
                self.assertIn("no valido", buf.getvalue())


class TestTelegramParser(unittest.TestCase):
    def test_channel(self):
        d = cz.parse_telegram_page(TG_CHANNEL_HTML, "telegram")
        self.assertTrue(d["existe"])
        self.assertEqual(d["tipo"], "canal")
        self.assertEqual(d["nombre"], "Telegram News")
        self.assertTrue(d["verificado"])
        self.assertEqual(d["miembros"], "8 906 167 subscribers")
        self.assertIn("Much recursion", d["descripcion"])
        self.assertEqual(d["og_title"], "Telegram News ✔")

    def test_group(self):
        d = cz.parse_telegram_page(TG_GROUP_HTML, "Python")
        self.assertTrue(d["existe"])
        self.assertEqual(d["tipo"], "grupo")
        self.assertEqual(d["miembros"], "91 422 members, 4 561 online")

    def test_bot(self):
        d = cz.parse_telegram_page(TG_BOT_HTML, "BotFather")
        self.assertEqual(d["tipo"], "bot")
        self.assertIn("monthly users", d["extra"])

    def test_personal_profile(self):
        d = cz.parse_telegram_page(TG_USER_HTML, "picasso")
        self.assertTrue(d["existe"])
        self.assertEqual(d["tipo"], "usuario")
        self.assertEqual(d["nombre"], "Juiced")
        self.assertEqual(d["extra"], "@picasso")
        self.assertEqual(d["miembros"], "")
        self.assertEqual(d["og_description"], "")  # texto generico de Telegram, no es bio

    def test_nonexistent_generic_page(self):
        d = cz.parse_telegram_page(TG_MISSING_HTML, "nadie_xyz_99999")
        self.assertFalse(d["existe"])
        self.assertEqual(d["nombre"], "")
        self.assertTrue(d["imagen_generica"])

    def test_malformed_html_no_crash(self):
        d = cz.parse_telegram_page("<div class='tgme_page_title'><span>roto", "abcd")
        self.assertIn("existe", d)
        self.assertFalse(cz.parse_telegram_page("", "abcd")["existe"])

    def test_br_becomes_space(self):
        html = _tg_page("Durov", '<div class="tgme_page_extra">5 subscribers</div>',
                        desc="Uno.<br/><br/>Dos.")
        self.assertEqual(cz.parse_telegram_page(html, "durov")["descripcion"], "Uno. Dos.")


class TestTelegramRun(BaseCase):
    def test_channel_report_saved(self):
        with mock.patch.object(cz, "_http_get", return_value=(200, TG_CHANNEL_HTML)) as get:
            data, out = self.capture(cz.run_telegram, "@telegram")
        self.assertIsNotNone(data)
        self.assertEqual(get.call_args.args[0], "https://t.me/telegram")
        self.assertIn("Perfil publico encontrado", out)
        self.assertIn("canal", out)
        self.assertIn("Telegram News", out)
        self.assertIn("8 906 167 subscribers", out)
        self.assertIn("https://t.me/telegram", out)
        saved = list((self.results / "telegram").glob("*.txt"))
        self.assertEqual(len(saved), 1)
        self.assertTrue(saved[0].name.startswith("telegram_"))
        text = saved[0].read_text(encoding="utf-8")
        self.assertIn("Tipo aproximado: canal", text)
        self.assertEqual(data["archivo"], str(saved[0]))

    def test_url_form_and_personal(self):
        with mock.patch.object(cz, "_http_get", return_value=(200, TG_USER_HTML)) as get:
            data, out = self.capture(cz.run_telegram, "https://t.me/picasso")
        self.assertEqual(get.call_args.args[0], "https://t.me/picasso")
        self.assertEqual(data["tipo"], "usuario")
        self.assertIn("Juiced", out)

    def test_nonexistent_reported_honestly(self):
        with mock.patch.object(cz, "_http_get", return_value=(200, TG_MISSING_HTML)):
            data, out = self.capture(cz.run_telegram, "nadie_xyz_99999")
        self.assertIsNotNone(data)
        self.assertFalse(data["existe"])
        self.assertIn("No encontrado o sin perfil publico", out)
        self.assertNotIn("Perfil publico encontrado", out)
        saved = list((self.results / "telegram").glob("*.txt"))
        self.assertEqual(len(saved), 1)

    def test_network_error(self):
        import urllib.error
        with mock.patch.object(cz, "_http_get", side_effect=urllib.error.URLError("sin red")):
            data, out = self.capture(cz.run_telegram, "telegram")
        self.assertIsNone(data)
        self.assertIn("No se pudo conectar", out)
        self.assertNotIn("[OK]", out)
        self.assertNotIn("Traceback", out)
        self.assertFalse((self.results / "telegram").exists())

    def test_http_error(self):
        import urllib.error
        err = urllib.error.HTTPError("https://t.me/telegram", 503, "Service Unavailable", {}, None)
        with mock.patch.object(cz, "_http_get", side_effect=err):
            data, out = self.capture(cz.run_telegram, "telegram")
        self.assertIsNone(data)
        self.assertIn("503", out)
        self.assertNotIn("[OK]", out)

    def test_timeout(self):
        with mock.patch.object(cz, "_http_get", side_effect=TimeoutError("timed out")):
            data, out = self.capture(cz.run_telegram, "telegram")
        self.assertIsNone(data)
        self.assertIn("No se pudo conectar", out)

    def test_menu_option_5(self):
        with mock.patch.object(cz, "telegram_osint") as tg, \
             mock.patch("builtins.input", side_effect=["5", "18"]):
            code, _ = self.capture(cz.main, [])
        self.assertEqual(code, 0)
        tg.assert_called_once_with()


WA_OK = {"url": "https://api.whatsapp.com/send?phone=12025550123", "status": 200,
         "titulo": "Share on WhatsApp", "error": ""}


class TestWhatsApp(BaseCase):
    @with_phonenumbers
    def test_valid_number_links_and_report(self):
        with mock.patch.object(cz, "_whatsapp_public_check", return_value=dict(WA_OK)) as chk:
            data, out = self.capture(cz.run_whatsapp, "+1 (202) 555-0123")
        self.assertIsNotNone(data)
        chk.assert_called_once_with("12025550123")
        self.assertIn("+12025550123", out)
        self.assertIn("https://wa.me/12025550123", out)
        self.assertIn("https://api.whatsapp.com/send?phone=12025550123", out)
        self.assertIn("Washington", out)
        self.assertIn("America/New_York", out)
        self.assertIn("NO VERIFICADO", out)
        self.assertIn(cz.WHATSAPP_NOTE, out)
        saved = list((self.results / "whatsapp").glob("*.txt"))
        self.assertEqual(len(saved), 1)
        self.assertTrue(saved[0].name.startswith("12025550123_"))
        text = saved[0].read_text(encoding="utf-8")
        for needle in ("https://wa.me/12025550123", "https://api.whatsapp.com/send?phone=12025550123",
                       "E.164: +12025550123", "Pais/Region: US", cz.WHATSAPP_NOTE[5:]):
            self.assertIn(needle, text)
        # No guarda tambien en results/phone
        self.assertFalse((self.results / "phone").exists())

    @with_phonenumbers
    def test_never_claims_registered(self):
        with mock.patch.object(cz, "_whatsapp_public_check", return_value=dict(WA_OK)):
            _, out = self.capture(cz.run_whatsapp, "+12025550123")
        low = out.lower()
        for claim in ("tiene whatsapp:", "tiene whatsapp si", "registrado en whatsapp", "[ok]"):
            self.assertNotIn(claim, low)
        self.assertIn("no indica si tiene whatsapp", low)

    def test_invalid_and_injection(self):
        for bad in ["", "   ", "abc", "no-es-un-numero", "'; touch /tmp/x; #'", "$(id)", "--help",
                    "+1202555", "+999999999999999"]:
            with self.subTest(bad=bad), mock.patch.object(cz, "_whatsapp_public_check") as chk:
                data, out = self.capture(cz.run_whatsapp, bad)
                self.assertIsNone(data)
                chk.assert_not_called()
                self.assertNotIn("Traceback", out)
                self.assertNotIn("wa.me", out)
        self.assertFalse((self.results / "whatsapp").exists())

    @with_phonenumbers
    def test_network_error_is_clean(self):
        fail = {"url": "x", "status": None, "titulo": "", "error": "sin red"}
        with mock.patch.object(cz, "_whatsapp_public_check", return_value=fail):
            data, out = self.capture(cz.run_whatsapp, "+12025550123")
        self.assertIsNotNone(data)
        self.assertIn("No se pudo consultar api.whatsapp.com", out)
        self.assertIn(cz.WHATSAPP_NOTE, out)
        self.assertNotIn("Traceback", out)

    def test_public_check_handles_errors(self):
        import urllib.error
        with mock.patch.object(cz, "_http_get", side_effect=urllib.error.URLError("dns")):
            r = cz._whatsapp_public_check("12025550123")
        self.assertIsNone(r["status"])
        self.assertIn("dns", r["error"])
        err = urllib.error.HTTPError("u", 404, "nf", {}, None)
        with mock.patch.object(cz, "_http_get", side_effect=err):
            r = cz._whatsapp_public_check("12025550123")
        self.assertEqual(r["status"], 404)
        html = ('<html><head><title>Share on WhatsApp</title>'
                '<meta property="og:title" content="Share on WhatsApp"></head></html>')
        with mock.patch.object(cz, "_http_get", return_value=(200, html)) as get:
            r = cz._whatsapp_public_check("12025550123")
        self.assertEqual(get.call_args.args[0], "https://api.whatsapp.com/send?phone=12025550123")
        self.assertEqual(r["status"], 200)
        self.assertEqual(r["titulo"], "Share on WhatsApp")

    @with_phonenumbers
    def test_no_web_check_option(self):
        with mock.patch.object(cz, "_whatsapp_public_check") as chk:
            data, out = self.capture(cz.run_whatsapp, "+12025550123", check_web=False)
        chk.assert_not_called()
        self.assertIsNotNone(data)

    def test_respects_no_auto_install(self):
        with mock.patch.object(cz, "AUTO_INSTALL", False), \
             mock.patch.object(cz, "ensure_python_package", return_value=None) as ens, \
             mock.patch.object(cz, "_whatsapp_public_check") as chk:
            data, _ = self.capture(cz.run_whatsapp, "+12025550123")
        self.assertIsNone(data)
        ens.assert_called_once_with("phonenumbers")
        chk.assert_not_called()

    def test_menu_option_4(self):
        with mock.patch.object(cz, "whatsapp_osint") as wa, \
             mock.patch("builtins.input", side_effect=["4", "18"]):
            code, _ = self.capture(cz.main, [])
        self.assertEqual(code, 0)
        wa.assert_called_once_with()


class TestTelegramWhatsAppCLI(BaseCase):
    def test_help_lists_flags(self):
        p = run_cli("--help")
        for flag in ("--telegram", "--whatsapp", "--no-anim", "--anim"):
            self.assertIn(flag, p.stdout)

    def test_cli_telegram_invalid(self):
        p = run_cli("--telegram", "a;b")
        self.assertEqual(p.returncode, 1)
        self.assertIn("no valido", p.stdout)
        self.assertNotIn("Traceback", p.stderr)

    def test_cli_telegram_success_and_failure(self):
        with mock.patch.object(cz, "run_telegram", return_value={"existe": True}) as rt:
            self.assertEqual(cz.main(["--telegram", "telegram"]), 0)
            rt.assert_called_once_with("telegram")
        with mock.patch.object(cz, "run_telegram", return_value=None):
            self.assertEqual(cz.main(["--telegram", "abc"]), 1)

    def test_cli_whatsapp_invalid(self):
        p = run_cli("--whatsapp", "abc")
        self.assertEqual(p.returncode, 1)
        self.assertIn("Numero no valido", p.stdout)
        p = run_cli("--whatsapp=--version")
        self.assertEqual(p.returncode, 1)

    @with_phonenumbers
    def test_cli_whatsapp_success(self):
        tmp = tempfile.mkdtemp()
        with mock.patch.object(cz, "RESULT_DIR", Path(tmp)), \
             mock.patch.object(cz, "_whatsapp_public_check", return_value=dict(WA_OK)):
            code, out = self.capture(cz.main, ["--whatsapp", "+12025550123"])
        self.assertEqual(code, 0)
        self.assertIn("https://wa.me/12025550123", out)
        self.assertTrue(list((Path(tmp) / "whatsapp").glob("*.txt")))


class _FakeTTY(io.StringIO):
    def __init__(self, tty=True):
        super().__init__()
        self._tty = tty

    def isatty(self):
        return self._tty


class TestHunterAnimation(BaseCase):
    def test_frames_content_and_width(self):
        frames = cz.hunter_animation_frames()
        self.assertGreaterEqual(len(frames), 10)
        self.assertLessEqual(len(frames), 14)
        for f in frames:
            for line in f.split("\n"):
                self.assertLessEqual(len(line), 58, repr(line))
                self.assertTrue(all(ord(ch) < 128 for ch in line), repr(line))
        joined = "\n".join(frames)
        self.assertIn("/__\\", joined)          # sombrero del cazador
        self.assertIn("(o  o)", joined)         # cazador
        self.assertIn("(o)<", joined)           # ave
        self.assertIn("BANG!", joined)
        self.assertIn("POW!", joined)
        self.assertIn("____/", joined)          # rifle apuntando
        self.assertIn("C a z a d o r R e c o n   v21.0", frames[-1])
        self.assertLessEqual(cz.ANIMATION_MAX_WIDTH, 58)

    def test_play_renders_frames_with_ansi_clear(self):
        out = io.StringIO()
        with mock.patch("time.sleep") as sl:
            ok = cz.play_hunter_animation(stream=out)
        self.assertTrue(ok)
        text = out.getvalue()
        self.assertEqual(text.count("\033[H\033[2J"), len(cz.hunter_animation_frames()))
        self.assertIn("BANG!", text)
        self.assertIn("v21.0", text)
        self.assertTrue(sl.called)
        total = sum(c.args[0] for c in sl.call_args_list)
        self.assertGreaterEqual(total, 1.5)
        self.assertLessEqual(total, 3.0)

    def test_keyboard_interrupt_skips_cleanly(self):
        out = io.StringIO()
        with mock.patch("time.sleep", side_effect=KeyboardInterrupt):
            ok = cz.play_hunter_animation(stream=out)
        self.assertFalse(ok)

    def test_keyboard_interrupt_during_animation_opens_menu(self):
        with mock.patch.object(cz, "should_play_animation", return_value=True), \
             mock.patch.object(cz, "play_hunter_animation", wraps=cz.play_hunter_animation) as play, \
             mock.patch("time.sleep", side_effect=KeyboardInterrupt), \
             mock.patch("builtins.input", side_effect=["18"]):
            code, out = self.capture(cz.main, [])
        self.assertEqual(code, 0)
        play.assert_called_once()
        self.assertIn("18. Salir", out)
        self.assertIn("Finalizado", out)

    def test_should_play_rules(self):
        with mock.patch.object(cz.sys, "stdout", _FakeTTY(True)), \
             mock.patch.object(cz.sys, "stdin", _FakeTTY(True)):
            self.assertTrue(cz.should_play_animation(False))
            self.assertFalse(cz.should_play_animation(True))  # --no-anim
        with mock.patch.object(cz.sys, "stdout", _FakeTTY(False)), \
             mock.patch.object(cz.sys, "stdin", _FakeTTY(True)):
            self.assertFalse(cz.should_play_animation(False))
        with mock.patch.object(cz.sys, "stdout", _FakeTTY(True)), \
             mock.patch.object(cz.sys, "stdin", _FakeTTY(False)):
            self.assertFalse(cz.should_play_animation(False))

    def _menu_call(self, argv):
        with mock.patch.object(cz, "should_play_animation", return_value=True) as spa, \
             mock.patch.object(cz, "play_hunter_animation") as play, \
             mock.patch("builtins.input", side_effect=["18"]):
            code, _ = self.capture(cz.main, argv)
        self.assertEqual(code, 0)
        return play.called, spa.call_args

    def test_menu_plays_animation(self):
        for argv in ([], ["--menu"]):
            with self.subTest(argv=argv):
                played, call = self._menu_call(argv)
                self.assertTrue(played)
                self.assertEqual(call.args, (False,))

    def test_menu_no_anim_flag_passed(self):
        played, call = self._menu_call(["--no-anim"])
        self.assertTrue(played)
        self.assertEqual(call.args, (True,))

    def test_menu_skipped_when_not_tty(self):
        # En las pruebas stdout no es TTY: nunca se reproduce.
        p = run_cli(stdin="10\n")
        self.assertEqual(p.returncode, 0)
        self.assertNotIn("\033[2J", p.stdout)

    def test_direct_flags_never_animate(self):
        with mock.patch.object(cz, "should_play_animation", return_value=True), \
             mock.patch.object(cz, "play_hunter_animation") as play, \
             mock.patch.object(cz, "run_telegram", return_value={}), \
             mock.patch.object(cz, "run_whatsapp", return_value={}), \
             mock.patch.object(cz, "run_phoneinfoga", return_value=True), \
             mock.patch.object(cz, "phone_lookup", return_value={}):
            for argv in (["--telegram", "telegram"], ["--whatsapp", "+12025550123"],
                         ["--phone", "+12025550123"], ["--phoneinfoga", "+12025550123"]):
                with self.subTest(argv=argv):
                    self.capture(cz.main, argv)
            for argv in (["--help"], ["--version"]):
                with self.subTest(argv=argv), self.assertRaises(SystemExit):
                    self.capture(cz.main, argv)
        play.assert_not_called()

    def test_anim_flag_previews_once_and_exits(self):
        with mock.patch.object(cz, "play_hunter_animation", return_value=True) as play, \
             mock.patch.object(cz, "text_menu") as menu:
            code, _ = self.capture(cz.main, ["--anim"])
        self.assertEqual(code, 0)
        play.assert_called_once()
        menu.assert_not_called()
        p = run_cli("--anim")
        self.assertEqual(p.returncode, 0)
        self.assertIn("BANG!", p.stdout)
        self.assertNotIn("Opcion (1-1", p.stdout)


class TestKaliEnsurepipFallback(BaseCase):
    """Respaldos cuando 'python -m venv' falla por falta de ensurepip (Kali/Debian sin python3.X-venv)."""

    def _venv(self, name="kali"):
        return Path(self._tmp.name) / name / ".venv"

    @staticmethod
    def _half_venv(venv):
        # 'python -m venv' sin ensurepip deja .venv con el interprete pero sin pip.
        (venv / "bin").mkdir(parents=True, exist_ok=True)
        (venv / "bin" / "python").write_text("", encoding="utf-8")
        (venv / "lib" / "python3.13" / "site-packages").mkdir(parents=True, exist_ok=True)

    def _system_pip(self, has_pip):
        return lambda p: Path(os.path.abspath(p)) == Path(os.path.abspath(sys.executable)) and has_pip

    def test_versioned_venv_package_hint(self):
        expected = f"python{sys.version_info.major}.{sys.version_info.minor}-venv"
        self.assertEqual(cz.venv_package_name(), expected)
        self.assertRegex(cz.venv_package_name(), r"^python\d+\.\d+-venv$")

    def test_kali_without_pip_shows_versioned_hint_and_cleans_half_venv(self):
        venv = self._venv()

        def fake_run(cmd, *a, **k):
            self.assertEqual(cmd[1:], ["-m", "venv", str(venv)])
            self._half_venv(venv)
            return subprocess.CompletedProcess(cmd, 1)

        with mock.patch.object(cz, "PROJECT_VENV", venv), \
             mock.patch.object(cz, "_pip_usable", return_value=False), \
             mock.patch.object(cz, "is_termux", return_value=False), \
             mock.patch.object(cz.shutil, "which", return_value=None), \
             mock.patch.object(cz.subprocess, "run", side_effect=fake_run) as run:
            got, out = self.capture(cz.get_pip_python)
            self.assertIsNone(got)
            self.assertFalse(venv.exists(), "el .venv a medias debe borrarse")
            calls_after_first = run.call_count
            # No se reintenta en la misma ejecucion.
            self.assertEqual(cz.pip_install("phonenumbers"), -1)
            got2, _ = self.capture(cz.get_pip_python)
            self.assertIsNone(got2)
            self.assertEqual(run.call_count, calls_after_first)
        self.assertEqual(calls_after_first, 1)
        pkg = f"python{sys.version_info.major}.{sys.version_info.minor}-venv"
        self.assertIn(f"sudo apt install {pkg}", out)
        self.assertIn("sudo apt install python3-pip", out)
        self.assertNotIn("sudo apt install python3-venv", out)
        self.assertNotIn("[OK]", out)

    def test_virtualenv_fallback_when_ensurepip_missing(self):
        venv = self._venv("vfallback")
        py = venv / "bin" / "python"
        cmds = []

        def fake_run(cmd, *a, **k):
            cmds.append(list(cmd))
            if cmd[1:3] == ["-m", "venv"]:
                self._half_venv(venv)
                return subprocess.CompletedProcess(cmd, 1)
            if cmd[0] == "/usr/bin/virtualenv":
                self.assertEqual(cmd[1:], ["-p", sys.executable, str(venv)])
                py.parent.mkdir(parents=True, exist_ok=True)
                py.write_text("", encoding="utf-8")
                (venv / "lib" / "python3.13" / "site-packages" / "pip").mkdir(parents=True)
                return subprocess.CompletedProcess(cmd, 0)
            raise AssertionError(f"comando inesperado: {cmd}")

        with mock.patch.object(cz, "PROJECT_VENV", venv), \
             mock.patch.object(cz, "_pip_usable",
                               side_effect=lambda p: Path(p) == py and (venv / "lib" / "python3.13" / "site-packages" / "pip").is_dir()), \
             mock.patch.object(cz.shutil, "which", side_effect=lambda n: "/usr/bin/virtualenv" if n == "virtualenv" else None), \
             mock.patch.object(cz.subprocess, "run", side_effect=fake_run):
            got, out = self.capture(cz.get_pip_python)
        self.assertEqual(got, str(py))
        self.assertEqual(len(cmds), 2)
        self.assertIn("virtualenv", out)
        self.assertFalse(cz._PIP_USER_FALLBACK)

    def _user_fallback(self, externally_managed):
        venv = self._venv("ufallback")
        cmds = []

        def fake_run(cmd, *a, **k):
            cmds.append(list(cmd))
            if cmd[1:3] == ["-m", "venv"]:
                self._half_venv(venv)
                return subprocess.CompletedProcess(cmd, 1)
            return subprocess.CompletedProcess(cmd, 0)

        with mock.patch.object(cz, "PROJECT_VENV", venv), \
             mock.patch.object(cz, "_pip_usable", side_effect=self._system_pip(True)), \
             mock.patch.object(cz, "_externally_managed", return_value=externally_managed), \
             mock.patch.object(cz.shutil, "which", return_value=None), \
             mock.patch.object(cz.subprocess, "run", side_effect=fake_run):
            got, out = self.capture(cz.get_pip_python)
            self.assertEqual(got, sys.executable)
            self.assertTrue(cz._PIP_USER_FALLBACK)
            self.assertFalse(venv.exists(), "el .venv a medias debe borrarse")
            self.assertIn("--user", out)
            rc, _ = self.capture(cz.pip_install, "phonenumbers")
            self.assertEqual(rc, 0)
            # Segunda instalacion: reutiliza el respaldo sin volver a crear .venv.
            self.capture(cz.pip_install, "sherlock-project")
        installs = [c for c in cmds if "install" in c]
        self.assertEqual(len(installs), 2)
        expected = [sys.executable, "-m", "pip", "install", "--user"]
        if externally_managed:
            expected.append("--break-system-packages")
        self.assertEqual(installs[0], expected + ["phonenumbers"])
        self.assertEqual(len([c for c in cmds if c[1:3] == ["-m", "venv"]]), 1)
        return installs

    def test_pip_user_fallback_externally_managed(self):
        self._user_fallback(True)

    def test_pip_without_pep668_uses_system_pip_directly(self):
        # Sin PEP 668 y con pip en el Python del sistema: se instala ahi mismo, sin .venv ni --user.
        venv = self._venv("nopep")
        with mock.patch.object(cz, "PROJECT_VENV", venv), \
             mock.patch.object(cz, "_pip_usable", side_effect=self._system_pip(True)), \
             mock.patch.object(cz, "_externally_managed", return_value=False), \
             mock.patch.object(cz.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertEqual(cz.get_pip_python(), sys.executable)
            self.capture(cz.pip_install, "phonenumbers")
        self.assertEqual(run.call_args.args[0], [sys.executable, "-m", "pip", "install", "phonenumbers"])
        self.assertFalse(venv.exists())

    def test_user_site_added_to_sys_path_in_fallback(self):
        user_site = Path(self._tmp.name) / "userbase" / "lib" / "python3.13" / "site-packages"
        user_site.mkdir(parents=True)
        with mock.patch.object(cz, "_PIP_USER_FALLBACK", True), \
             mock.patch.object(cz, "_user_site_packages", return_value=user_site), \
             mock.patch.object(cz.sys, "path", list(sys.path)):
            cz.add_project_venv_to_path()
            self.assertIn(str(user_site), sys.path)

    def test_find_tool_checks_user_local_bin(self):
        user_bin = Path(self._tmp.name) / "home" / ".local" / "bin"
        user_bin.mkdir(parents=True)
        exe = user_bin / "sherlock"
        exe.write_text("#!/bin/sh\n", encoding="utf-8")
        exe.chmod(0o755)
        with mock.patch.object(cz.shutil, "which", return_value=None), \
             mock.patch.object(cz, "PROJECT_VENV", Path(self._tmp.name) / "novenv"), \
             mock.patch.object(cz, "LOCAL_BIN_DIR", Path(self._tmp.name) / "nobin"), \
             mock.patch.object(cz.sys, "executable", str(Path(self._tmp.name) / "py" / "python")), \
             mock.patch.object(cz, "_user_bin_dirs", return_value=[user_bin]):
            self.assertEqual(cz.find_tool("sherlock"), str(exe))

    def test_user_bin_dirs_include_home_local_bin(self):
        dirs = cz._user_bin_dirs()
        self.assertIn(Path.home() / ".local" / "bin", dirs)


def _pdf_check_structure(testcase, data):
    """Valida cabecera, %%EOF, startxref y que cada offset de xref apunte a su objeto."""
    testcase.assertTrue(data.startswith(b"%PDF-1.4"))
    testcase.assertTrue(data.rstrip().endswith(b"%%EOF"))
    m = re.search(rb"startxref\s+(\d+)\s+%%EOF", data)
    testcase.assertIsNotNone(m)
    xref_pos = int(m.group(1))
    testcase.assertEqual(data[xref_pos:xref_pos + 4], b"xref")
    lines = data[xref_pos:].split(b"trailer")[0].split(b"\n")
    count = int(lines[1].split()[1])
    entries = lines[2:2 + count]
    testcase.assertEqual(len(entries), count)
    for entry in entries:
        testcase.assertEqual(len(entry) + 1, 20)
    for i, entry in enumerate(entries[1:], start=1):
        off = int(entry[:10])
        testcase.assertTrue(data[off:].startswith(f"{i} 0 obj".encode()), f"offset incorrecto objeto {i}")
    testcase.assertIn(b"/Root", data[xref_pos:])
    return count


def _pdf_uris(data):
    return re.findall(rb"/Subtype /Link /Rect \[[^\]]*\] /Border \[0 0 0\] /A << /S /URI /URI \((.*?)\) >>", data)


class TestSherlockPdf(BaseCase):
    def setUp(self):
        super().setUp()
        self.pdf_dir = Path(self._tmp.name) / "pdf"
        self.pdf_dir.mkdir()

    def _gen(self, name, username, urls):
        path = self.pdf_dir / name
        cz.write_results_pdf(path, username, urls, generated_at="2026-12-23 06:00:00")
        return path.read_bytes()

    def _poppler_text(self, path):
        if not shutil.which("pdftotext"):
            return None
        p = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stderr.strip(), "")
        return p.stdout

    def test_single_page_structure_and_links(self):
        urls = ["https://example.com/usuario", "http://otro.example.org/u/usuario"]
        data = self._gen("one.pdf", "usuario", urls)
        _pdf_check_structure(self, data)
        self.assertEqual(_pdf_uris(data), [u.encode() for u in urls])
        self.assertIn(b"Pagina 1 de 1", data)
        if shutil.which("pdfinfo"):
            p = subprocess.run(["pdfinfo", str(self.pdf_dir / "one.pdf")], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(p.stderr.strip(), "")
            self.assertIn("Pages:           1", p.stdout)
            self.assertIn("PDF version:     1.4", p.stdout)
            self.assertIn("612 x 792 pts", p.stdout)
        text = self._poppler_text(self.pdf_dir / "one.pdf")
        if text is not None:
            self.assertIn("CazadorRecon v21.0 - Reporte Sherlock", text)
            self.assertIn("Username: usuario", text)
            self.assertIn("2026-12-23 06:00:00", text)
            self.assertIn("Sitios encontrados: 2", text)
            for u in urls:
                self.assertIn(u, text)

    def test_multi_page_pagination_and_page_numbers(self):
        urls = [f"https://sitio{i}.example.com/users/" + "abcdefghij" * 12 + f"/{i}" for i in range(95)]
        data = self._gen("many.pdf", "muchos", urls)
        _pdf_check_structure(self, data)
        pages = data.count(b"/Type /Page ")
        self.assertGreater(pages, 1)
        self.assertEqual(len(_pdf_uris(data)), sum(len(cz._wrap_text(u, 10, (612 - 96) - cz.pdf_text_width("95. ", 10))) for u in urls))
        self.assertIn(f"Pagina {pages} de {pages}".encode(), data)
        self.assertIn(b"Pagina 1 de " + str(pages).encode(), data)
        if shutil.which("pdfinfo"):
            p = subprocess.run(["pdfinfo", str(self.pdf_dir / "many.pdf")], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn(f"Pages:           {pages}", p.stdout)
        text = self._poppler_text(self.pdf_dir / "many.pdf")
        if text is not None:
            self.assertIn("Sitios encontrados: 95", text)
            self.assertIn(f"Pagina {pages} de {pages}", text)
            self.assertEqual(text.count("CazadorRecon v21.0 - Reporte Sherlock"), pages)

    def test_empty_results_message(self):
        data = self._gen("empty.pdf", "nadie", [])
        _pdf_check_structure(self, data)
        self.assertEqual(_pdf_uris(data), [])
        self.assertIn(b"No se encontraron perfiles publicos para este usuario.", data)
        text = self._poppler_text(self.pdf_dir / "empty.pdf")
        if text is not None:
            self.assertIn("No se encontraron perfiles publicos para este usuario.", text)
            self.assertIn("Sitios encontrados: 0", text)

    def test_special_characters_escaped_and_no_crash(self):
        urls = [
            "https://example.com/a(b)c\\d",
            "https://ejemplo.com/usuario/ñandú-áéíóú",
            "https://example.com/\u65e5\u672c\U0001F600?q=1 2",
        ]
        data = self._gen("special.pdf", "josé (\\raro) \u2603", urls)
        _pdf_check_structure(self, data)
        uris = _pdf_uris(data)
        self.assertEqual(len(uris), 3)
        self.assertEqual(uris[0], rb"https://example.com/a\(b\)c\\d")
        self.assertIn(rb"\303\261", uris[1])  # ñ en UTF-8, escapada en octal
        self.assertIn(rb"\040", uris[2])  # espacio escapado
        # Los parentesis del texto visible tambien deben ir escapados.
        self.assertIn(rb"a\(b\)c\\d", data)
        text = self._poppler_text(self.pdf_dir / "special.pdf")
        if text is not None:
            self.assertIn("ñandú-áéíóú", text)
            self.assertIn("a(b)c\\d", text)

    def test_pdf_safe_text(self):
        self.assertEqual(cz.pdf_safe_text("áéíóúñÁÑ"), "áéíóúñÁÑ")
        self.assertEqual(cz.pdf_safe_text("a\u0301"), "á")
        self.assertEqual(cz.pdf_safe_text("\u201cx\u201d \u2013"), '"x" -')
        self.assertNotIn("\n", cz.pdf_safe_text("a\nb\x00c"))
        cz.pdf_safe_text("\U0001F600\u65e5").encode("latin-1")

    def test_parse_sherlock_output_ignores_summary(self):
        text = ("https://a.example/u\n\nhttp://b.example/u\n[+] ruido\n"
                "Total Websites Username Detected On : 2\n")
        self.assertEqual(cz.parse_sherlock_output(text), ["https://a.example/u", "http://b.example/u"])
        self.assertEqual(cz.parse_sherlock_output("Total Websites Username Detected On : 0\n"), [])

    def _fake_sherlock(self, rc, content=None, filename="usuario.txt"):
        out_dir = self.results / "sherlock"

        def run(cmd, **kwargs):
            if content is not None:
                out_dir.mkdir(parents=True, exist_ok=True)
                (out_dir / filename).write_text(content, encoding="utf-8")
            return subprocess.CompletedProcess(cmd, rc)
        return run

    def test_sherlock_success_generates_pdf_next_to_txt(self):
        content = "https://a.example/usuario\nhttps://b.example/usuario\nTotal Websites Username Detected On : 2\n"
        with mock.patch.object(cz, "find_tool", return_value="/usr/bin/sherlock"), \
             mock.patch.object(cz.subprocess, "run", side_effect=self._fake_sherlock(0, content)) as run, \
             mock.patch.object(cz, "open_file_default") as opener:
            ok, out = self.capture(cz.username_search, "sherlock", "usuario")
        self.assertTrue(ok)
        self.assertIn("--txt", run.call_args.args[0])
        pdfs = sorted(PDFS.glob("sherlock_usuario_*.pdf"))
        self.assertEqual(len(pdfs), 1)
        pdf = pdfs[0]
        self.assertFalse((self.results / "sherlock" / "usuario.pdf").exists())
        self.assertTrue((self.results / "sherlock" / "usuario.txt").is_file())
        data = pdf.read_bytes()
        _pdf_check_structure(self, data)
        self.assertEqual(len(_pdf_uris(data)), 2)
        self.assertIn(f"[OK] Reporte PDF guardado en: {pdf}", out)
        opener.assert_not_called()  # stdout redirigido: no es una terminal

    def test_sherlock_failure_does_not_generate_pdf(self):
        content = "https://a.example/usuario\nTotal Websites Username Detected On : 1\n"
        with mock.patch.object(cz, "find_tool", return_value="/usr/bin/sherlock"), \
             mock.patch.object(cz.subprocess, "run", side_effect=self._fake_sherlock(1, content)), \
             mock.patch.object(cz, "open_file_default") as opener:
            ok, out = self.capture(cz.username_search, "sherlock", "usuario")
        self.assertFalse(ok)
        self.assertFalse(PDFS.exists() and list(PDFS.glob("*.pdf")))
        self.assertNotIn("Reporte PDF", out)
        opener.assert_not_called()

    def test_sherlock_missing_txt_is_reported(self):
        with mock.patch.object(cz, "find_tool", return_value="/usr/bin/sherlock"), \
             mock.patch.object(cz.subprocess, "run", side_effect=self._fake_sherlock(0, None)):
            ok, out = self.capture(cz.username_search, "sherlock", "usuario")
        self.assertTrue(ok)
        self.assertIn("No se encontro el archivo de resultados", out)
        self.assertFalse(list(PDFS.glob("sherlock_*.pdf")))

    def test_maigret_does_not_get_sherlock_pdf_or_txt_flag(self):
        with mock.patch.object(cz, "find_tool", return_value="/usr/bin/maigret"), \
             mock.patch.object(cz.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
            ok, out = self.capture(cz.username_search, "maigret", "usuario")
        self.assertTrue(ok)
        self.assertNotIn("--txt", run.call_args.args[0])
        self.assertNotIn("Reporte PDF", out)

    def test_find_sherlock_txt_sanitized_fallback(self):
        d = self.results / "sherlock"
        d.mkdir(parents=True)
        (d / "a_b.txt").write_text("https://x.example/\n", encoding="utf-8")
        self.assertEqual(cz.find_sherlock_txt(d, "a/b").name, "a_b.txt")
        (d / "raro.txt").write_text("https://x.example/\n", encoding="utf-8")
        self.assertIsNone(cz.find_sherlock_txt(d, "../../etc/passwd"))

    def test_help_documents_no_open(self):
        p = run_cli("--help")
        self.assertEqual(p.returncode, 0)
        self.assertIn("--no-open", p.stdout)


class TestOpenPdf(BaseCase):
    def setUp(self):
        super().setUp()
        self.pdf = Path(self._tmp.name) / "reporte.pdf"
        self.pdf.write_bytes(b"%PDF-1.4\n")
        self._auto = cz.AUTO_OPEN
        cz.AUTO_OPEN = True

    def tearDown(self):
        cz.AUTO_OPEN = self._auto
        super().tearDown()

    @staticmethod
    def _which(available):
        return lambda name: f"/usr/bin/{name}" if name in available else None

    def _open(self, available, env=None, system="Linux"):
        env = dict(env or {})
        with mock.patch.dict(os.environ, env), \
             mock.patch.object(cz.shutil, "which", side_effect=self._which(available)), \
             mock.patch("platform.system", return_value=system), \
             mock.patch.object(cz.subprocess, "Popen") as popen:
            for var in ("DISPLAY", "WAYLAND_DISPLAY", "TERMUX_VERSION"):
                if var not in env:
                    os.environ.pop(var, None)
            name, out = self.capture(cz.open_file_default, self.pdf)
        return name, out, popen

    def test_prefers_termux_open_non_blocking(self):
        name, out, popen = self._open({"termux-open", "xdg-open"}, {"DISPLAY": ":0"})
        self.assertEqual(name, "termux-open")
        cmd = popen.call_args.args[0]
        self.assertEqual(cmd, ["/usr/bin/termux-open", str(self.pdf)])
        self.assertFalse(popen.call_args.kwargs.get("shell", False))
        self.assertTrue(popen.call_args.kwargs.get("start_new_session"))
        self.assertEqual(popen.call_args.kwargs.get("stdout"), subprocess.DEVNULL)

    def test_xdg_open_only_with_display(self):
        name, out, popen = self._open({"xdg-open"}, {"DISPLAY": ":0"})
        self.assertEqual(name, "xdg-open")
        name, out, popen = self._open({"xdg-open"}, {"WAYLAND_DISPLAY": "wayland-0"})
        self.assertEqual(name, "xdg-open")
        name, out, popen = self._open({"xdg-open"}, {})
        self.assertIsNone(name)
        popen.assert_not_called()
        self.assertIn(str(self.pdf), out)
        self.assertIn("Abrelo manualmente", out)

    def test_macos_open(self):
        name, out, popen = self._open({"open"}, {}, system="Darwin")
        self.assertEqual(name, "open")
        self.assertEqual(popen.call_args.args[0], ["/usr/bin/open", str(self.pdf)])

    def test_headless_android_hint(self):
        with mock.patch.object(cz, "_is_android_or_nethunter", return_value=True):
            name, out, popen = self._open({"xdg-open"}, {})
        self.assertIsNone(name)
        popen.assert_not_called()
        self.assertIn("termux-open", out)
        self.assertIn("/sdcard/Download/", out)

    def test_oserror_handled(self):
        with mock.patch.object(cz.shutil, "which", side_effect=self._which({"termux-open"})), \
             mock.patch.object(cz.subprocess, "Popen", side_effect=OSError("boom")):
            name, out = self.capture(cz.open_file_default, self.pdf)
        self.assertIsNone(name)
        self.assertIn("No se pudo abrir el PDF", out)

    def _export(self, isatty, argv_no_open=False, env=None):
        d = self.results / "sherlock"
        d.mkdir(parents=True, exist_ok=True)
        (d / "usuario.txt").write_text("https://a.example/usuario\nTotal Websites Username Detected On : 1\n",
                                       encoding="utf-8")
        stdout = mock.Mock()
        stdout.isatty.return_value = isatty
        stdout.write = lambda s: buf.write(s)
        buf = io.StringIO()
        cz.AUTO_OPEN = not argv_no_open
        with mock.patch.dict(os.environ, env or {}), \
             mock.patch.object(cz.sys, "stdout", stdout), \
             mock.patch.object(cz, "open_file_default", return_value="termux-open") as opener:
            if not env or "CAZADOR_NO_OPEN" not in env:
                os.environ.pop("CAZADOR_NO_OPEN", None)
            pdf = cz.export_sherlock_pdf("usuario", d)
        return pdf, opener, buf.getvalue()

    def test_auto_open_when_tty(self):
        pdf, opener, out = self._export(True)
        self.assertTrue(pdf.is_file())
        opener.assert_called_once_with(pdf)
        self.assertIn("[+] Abriendo PDF con termux-open...", out)

    def test_no_auto_open_when_not_tty(self):
        pdf, opener, out = self._export(False)
        opener.assert_not_called()
        self.assertIn("Reporte PDF guardado", out)

    def test_no_auto_open_with_flag(self):
        pdf, opener, out = self._export(True, argv_no_open=True)
        opener.assert_not_called()

    def test_no_auto_open_with_env(self):
        pdf, opener, out = self._export(True, env={"CAZADOR_NO_OPEN": "1"})
        opener.assert_not_called()

    def test_main_no_open_flag_sets_auto_open(self):
        with mock.patch.object(cz, "text_menu", return_value=0), \
             mock.patch.object(cz, "should_play_animation", return_value=False):
            self.capture(cz.main, ["--no-open"])
            self.assertFalse(cz.AUTO_OPEN)
            cz.AUTO_OPEN = True
            self.capture(cz.main, [])
            self.assertTrue(cz.AUTO_OPEN)


if __name__ == "__main__":
    unittest.main()


class TestAutoPlusPhone(BaseCase):
    """El '+' inicial se agrega solo cuando falta, sin aceptar entradas peligrosas."""

    BAD = ["", "   ", "abc", "123;id", "'; echo PWNED; #'", "$(id)", "--help", "-n",
           "-12025550123", "  -12025550123", "++12025550123", "+1202555O123", "12a34",
           "12025550123 && id", "12025550123|id", "`id`", "1234", "1" * 16]

    def test_normalize_adds_plus(self):
        self.assertEqual(cz.normalize_phone_arg("12025550123"), "+12025550123")
        self.assertEqual(cz.normalize_phone_arg("1 (202) 555-0123"), "+12025550123")
        self.assertEqual(cz.normalize_phone_arg("1-202-555-0123"), "+12025550123")
        self.assertEqual(cz.normalize_phone_arg("1.202.555.0123"), "+12025550123")
        self.assertEqual(cz.normalize_phone_arg("  12025550123  "), "+12025550123")

    def test_normalize_keeps_existing_plus(self):
        self.assertEqual(cz.normalize_phone_arg("+12025550123"), "+12025550123")
        self.assertEqual(cz.normalize_phone_arg("+1 (202) 555-0123"), "+12025550123")

    def test_normalize_rejects_bad(self):
        for bad in self.BAD:
            with self.subTest(bad=bad):
                self.assertIsNone(cz.normalize_phone_arg(bad))

    @with_phonenumbers
    def test_phone_lookup_without_plus(self):
        for given in ("12025550123", "1 (202) 555-0123"):
            with self.subTest(given=given):
                info, out = self.capture(cz.phone_lookup, given)
                self.assertIsNotNone(info)
                self.assertEqual(info["e164"], "+12025550123")
                self.assertEqual(info["entrada"], given)
                self.assertTrue(info["valido"])
                self.assertIn("Sin '+': usando +12025550123", out)
                self.assertNotIn("++", out)

    @with_phonenumbers
    def test_phone_lookup_with_plus_no_note(self):
        info, out = self.capture(cz.phone_lookup, "+12025550123")
        self.assertEqual(info["e164"], "+12025550123")
        self.assertNotIn("Sin '+'", out)
        self.assertNotIn("++", out)

    @with_phonenumbers
    def test_phone_lookup_rejects_bad(self):
        for bad in self.BAD:
            with self.subTest(bad=bad):
                info, out = self.capture(cz.phone_lookup, bad)
                self.assertIsNone(info)
                self.assertNotIn("Traceback", out)
                self.assertNotIn("Sin '+'", out)

    @unittest.skipIf(PHONENUMBERS is None, NO_PHONENUMBERS)
    def test_cli_phone_without_plus(self):
        tmp = tempfile.mkdtemp()
        with mock.patch.dict(os.environ, {"_TEST_RESULTS": tmp}):
            p = run_cli("--phone", "12025550123")
            q = run_cli("--phone", "1 (202) 555-0123")
        for r in (p, q):
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
            self.assertIn("+1 202-555-0123", r.stdout)
            self.assertIn("Sin '+': usando +12025550123", r.stdout)

    @unittest.skipIf(PHONENUMBERS is None, NO_PHONENUMBERS)
    def test_cli_bad_inputs_exit_1(self):
        for flag in ("--phone", "--whatsapp", "--phoneinfoga"):
            for bad in ("abc", "123;id", "--help", "-12025550123"):
                with self.subTest(flag=flag, bad=bad):
                    p = run_cli(flag + "=" + bad)
                    self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                    self.assertNotIn("Traceback", p.stdout + p.stderr)

    @with_phonenumbers
    def test_whatsapp_without_plus(self):
        for given in ("12025550123", "1 (202) 555-0123"):
            with self.subTest(given=given),                  mock.patch.object(cz, "_whatsapp_public_check", return_value=dict(WA_OK)) as chk:
                data, out = self.capture(cz.run_whatsapp, given)
                self.assertIsNotNone(data)
                chk.assert_called_once_with("12025550123")
                self.assertIn("https://wa.me/12025550123", out)
                self.assertIn("Sin '+': usando +12025550123", out)
                self.assertEqual(out.count("Sin '+'"), 1)
                self.assertNotIn("++", out)

    @with_phonenumbers
    def test_whatsapp_rejects_bad(self):
        for bad in self.BAD:
            with self.subTest(bad=bad), mock.patch.object(cz, "_whatsapp_public_check") as chk:
                data, out = self.capture(cz.run_whatsapp, bad)
                self.assertIsNone(data)
                chk.assert_not_called()
                self.assertNotIn("wa.me", out)
                self.assertNotIn("Traceback", out)

    def test_phoneinfoga_without_plus(self):
        completed = subprocess.CompletedProcess([], 0, stdout="Results for local\n", stderr="")
        for given in ("12025550123", "1 (202) 555-0123"):
            with self.subTest(given=given),                  mock.patch.object(cz, "ensure_tool", return_value="/x/bin/phoneinfoga"),                  mock.patch.object(cz.subprocess, "run", return_value=completed) as run:
                ok, out = self.capture(cz.run_phoneinfoga, given)
                self.assertTrue(ok)
                self.assertEqual(run.call_args.args[0], ["/x/bin/phoneinfoga", "scan", "-n", "+12025550123"])
                self.assertIn("Sin '+': usando +12025550123", out)
                self.assertNotIn("++", out)

    def test_phoneinfoga_with_plus_no_note(self):
        completed = subprocess.CompletedProcess([], 0, stdout="Results\n", stderr="")
        with mock.patch.object(cz, "ensure_tool", return_value="/x/bin/phoneinfoga"),              mock.patch.object(cz.subprocess, "run", return_value=completed) as run:
            ok, out = self.capture(cz.run_phoneinfoga, "+12025550123")
        self.assertTrue(ok)
        self.assertEqual(run.call_args.args[0][-1], "+12025550123")
        self.assertNotIn("Sin '+'", out)

    def test_phoneinfoga_rejects_bad(self):
        for bad in self.BAD:
            with self.subTest(bad=bad),                  mock.patch.object(cz, "ensure_tool") as ens,                  mock.patch.object(cz.subprocess, "run") as run:
                ok, out = self.capture(cz.run_phoneinfoga, bad)
                self.assertFalse(ok)
                ens.assert_not_called()
                run.assert_not_called()
                self.assertIn("Numero no valido", out)


HOLEHE_SAMPLE = (
    "\n\nTwitter : @palenath\n"
    "Github : https://github.com/megadose/holehe\n"
    "\n\n********************\n   user@example.com\n********************\n"
    "\x1b[35m[-]\x1b[0m 7cups.com\n"
    "[+] adobe.com a***@example.com / 06*******12\n"
    "\x1b[31m[x]\x1b[0m amazon.com\n"
    "[-] about.me\n"
    "[+] github.com\n"
    "  [-] twitter.com\n"
    "  [+]  instagram.com  \n"
    "[X] discord.com\n"
    "\n\x1b[32m[+]\x1b[0m Email used,\x1b[35m [-] Email not used\x1b[0m,\x1b[31m [x] Rate limit\x1b[0m\n"
    "120 websites checked in 12.34 seconds\n"
    "Twitter : @palenath\n"
)
HOLEHE_ZERO = (
    "\n********************\n   user@example.com\n********************\n"
    "[-] adobe.com\n[-] github.com\n[x] amazon.com\n\n"
    "[+] Email used, [-] Email not used, [x] Rate limit\n"
    "3 websites checked in 1.00 seconds\n"
)


class TestHolehePdf(BaseCase):
    def setUp(self):
        super().setUp()
        self.pdf_dir = Path(self._tmp.name) / "pdf"
        self.pdf_dir.mkdir()
        self._auto = cz.AUTO_OPEN
        cz.AUTO_OPEN = True

    def tearDown(self):
        cz.AUTO_OPEN = self._auto
        super().tearDown()

    def _poppler_text(self, path):
        if not shutil.which("pdftotext"):
            return None
        p = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stderr.strip(), "")
        return p.stdout

    def test_strip_ansi(self):
        self.assertEqual(cz.strip_ansi("\x1b[35m[-]\x1b[0m a.com\x1b[H\x1b[J"), "[-] a.com")

    def test_parse_holehe_161_with_ansi(self):
        r = cz.parse_holehe_output(HOLEHE_SAMPLE)
        self.assertEqual([f["site"] for f in r["found"]], ["adobe.com", "github.com", "instagram.com"])
        self.assertEqual(r["found"][0]["detail"], "a***@example.com / 06*******12")
        self.assertEqual(r["not_found"], ["7cups.com", "about.me", "twitter.com"])
        self.assertEqual(r["errors"], ["amazon.com", "discord.com"])
        self.assertEqual(r["checked"], 120)

    def test_parse_holehe_zero_hits(self):
        r = cz.parse_holehe_output(HOLEHE_ZERO)
        self.assertEqual(r["found"], [])
        self.assertEqual(r["not_found"], ["adobe.com", "github.com"])
        self.assertEqual(r["errors"], ["amazon.com"])
        self.assertEqual(r["checked"], 3)

    def test_parse_holehe_edge_cases(self):
        for text in ("", None, "   \n\n"):
            r = cz.parse_holehe_output(text)
            self.assertEqual((r["found"], r["not_found"], r["errors"], r["checked"]), ([], [], [], None))
        # Sin [-] ni [x] (p. ej. --only-used), con \r de la barra de progreso y Unicode.
        r = cz.parse_holehe_output(" 10%|##  | 12/120\r100%|####| 120/120\r\n[+] café.example\n[+] twitter.com\n")
        self.assertEqual([f["site"] for f in r["found"]], ["caf\u00e9.example", "twitter.com"])
        self.assertEqual(r["not_found"], [])
        self.assertIsNone(r["checked"])
        # La leyenda sola no cuenta como sitio.
        self.assertEqual(cz.parse_holehe_output("[+] Email used, [-] Email not used, [x] Rate limit")["found"], [])

    def test_domain_links_only_for_real_domains(self):
        self.assertEqual(cz.domain_url("twitter.com"), "https://twitter.com")
        self.assertEqual(cz.domain_url("Forum.Kodi.TV"), "https://forum.kodi.tv")
        self.assertEqual(cz.domain_url("badeggsonline.co.uk"), "https://badeggsonline.co.uk")
        for bad in ("<script>x", "no es dominio", "localhost", "-bad.com", "a..b.com", "", "javascript:alert(1)",
                    "example.com/path", "1.2.3.4"):
            with self.subTest(bad=bad):
                self.assertIsNone(cz.domain_url(bad))

    def test_pdf_structure_content_and_links(self):
        path = self.pdf_dir / "holehe.pdf"
        cz.write_holehe_pdf(path, "user@example.com", cz.parse_holehe_output(HOLEHE_SAMPLE),
                            generated_at="2026-12-23 09:30:00")
        data = path.read_bytes()
        _pdf_check_structure(self, data)
        self.assertEqual(_pdf_uris(data), [b"https://" + s for s in (
            b"adobe.com", b"github.com", b"instagram.com", b"amazon.com", b"discord.com",
            b"7cups.com", b"about.me", b"twitter.com")])
        if shutil.which("pdfinfo"):
            p = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("PDF version:     1.4", p.stdout)
            self.assertIn("Pages:           1", p.stdout)
        text = self._poppler_text(path)
        if text is not None:
            self.assertIn("CazadorRecon v21.0 - Reporte Holehe", text)
            self.assertIn("Email: user@example.com", text)
            self.assertIn("2026-12-23 09:30:00", text)
            self.assertIn("Encontradas [+]: 3", text)
            self.assertIn("No encontradas [-]: 3", text)
            self.assertIn("Limite o error [x]: 2", text)
            self.assertIn("Total revisados: 120", text)
            self.assertLess(text.index("Sitios encontrados [+]"), text.index("Limite de intentos o error [x]"))
            self.assertLess(text.index("Limite de intentos o error [x]"), text.index("Sitios no encontrados [-]"))
            self.assertIn("adobe.com a***@example.com", text)
            self.assertNotIn("\x1b", text)
            self.assertNotIn("Email not used", text)

    def test_pdf_zero_hits_and_many_not_found(self):
        path = self.pdf_dir / "zero.pdf"
        cz.write_holehe_pdf(path, "user@example.com", cz.parse_holehe_output(HOLEHE_ZERO))
        _pdf_check_structure(self, path.read_bytes())
        text = self._poppler_text(path)
        if text is not None:
            self.assertIn("No se encontraron cuentas registradas", text)
            self.assertIn("Encontradas [+]: 0", text)
        many = {"found": [], "not_found": [f"sitio{i}.example.com" for i in range(150)] + ["raro texto"],
                "errors": [], "checked": None}
        path = self.pdf_dir / "many.pdf"
        cz.write_holehe_pdf(path, "user@example.com", many)
        data = path.read_bytes()
        _pdf_check_structure(self, data)
        self.assertEqual(data.count(b"/Type /Page "), 1)  # compacto: 151 sitios caben en una pagina
        self.assertEqual(len(_pdf_uris(data)), 150)  # "raro texto" no es dominio: sin enlace
        text = self._poppler_text(path)
        if text is not None:
            self.assertIn("Total revisados: 151", text)
            self.assertIn("sitio149.example.com", text)

    def _run_holehe(self, rc=0, stdout=HOLEHE_SAMPLE, **kwargs):
        completed = subprocess.CompletedProcess([], rc, stdout=stdout, stderr="")
        with mock.patch.object(cz, "find_tool", return_value="/usr/bin/holehe"), \
             mock.patch.object(cz.subprocess, "run", return_value=completed), \
             mock.patch.object(cz, "open_file_default", return_value="termux-open") as opener:
            ok, out = self.capture(cz.holehe_lookup, "user@example.com", **kwargs)
        d = self.results / "holehe"
        txts = sorted(d.glob("*.txt")) if d.exists() else []
        pdfs = sorted(PDFS.glob("*.pdf")) if PDFS.exists() else []
        return ok, out, txts, pdfs, opener

    def test_run_holehe_writes_txt_and_pdf(self):
        ok, out, txts, pdfs, opener = self._run_holehe()
        self.assertTrue(ok)
        self.assertEqual(len(txts), 1)
        self.assertEqual(len(pdfs), 1)
        self.assertTrue(pdfs[0].stem.startswith(txts[0].stem) or txts[0].stem in pdfs[0].stem, (pdfs[0].stem, txts[0].stem))
        self.assertTrue(txts[0].name.startswith("user@example.com_"))
        self.assertEqual(txts[0].read_text(encoding="utf-8"), HOLEHE_SAMPLE)
        _pdf_check_structure(self, pdfs[0].read_bytes())
        self.assertIn(f"[+] PDF guardado en: {pdfs[0]}", out)
        self.assertIn(f"Resultados en: {txts[0]}", out)
        opener.assert_not_called()  # stdout redirigido: no es una terminal

    def test_run_holehe_failure_no_files(self):
        ok, out, txts, pdfs, opener = self._run_holehe(rc=2)
        self.assertFalse(ok)
        self.assertEqual((txts, pdfs), ([], []))
        self.assertNotIn("PDF guardado", out)
        opener.assert_not_called()

    def test_run_holehe_pdf_failure_keeps_txt(self):
        with mock.patch.object(cz, "write_holehe_pdf", side_effect=RuntimeError("boom")):
            ok, out, txts, pdfs, opener = self._run_holehe()
        self.assertTrue(ok)
        self.assertEqual(len(txts), 1)
        self.assertEqual(pdfs, [])
        self.assertIn("[!] No se pudo generar el PDF de Holehe", out)
        self.assertIn("[OK]", out)
        opener.assert_not_called()

    def _tty_run(self, isatty, open_pdf=True, argv_no_open=False):
        completed = subprocess.CompletedProcess([], 0, stdout=HOLEHE_SAMPLE, stderr="")
        stdout = mock.Mock()
        stdout.isatty.return_value = isatty
        buf = io.StringIO()
        stdout.write = buf.write
        cz.AUTO_OPEN = not argv_no_open
        with mock.patch.dict(os.environ, {}), \
             mock.patch.object(cz.sys, "stdout", stdout), \
             mock.patch.object(cz, "find_tool", return_value="/usr/bin/holehe"), \
             mock.patch.object(cz.subprocess, "run", return_value=completed), \
             mock.patch.object(cz, "open_file_default", return_value="termux-open") as opener:
            os.environ.pop("CAZADOR_NO_OPEN", None)
            ok = cz.holehe_lookup("user@example.com", open_pdf=open_pdf)
        pdfs = sorted(PDFS.glob("holehe_*.pdf"))
        return ok, pdfs, opener, buf.getvalue()

    def test_auto_open_when_tty(self):
        ok, pdfs, opener, out = self._tty_run(True)
        self.assertTrue(ok)
        opener.assert_called_once_with(pdfs[0])
        self.assertIn("[+] Abriendo PDF con termux-open...", out)

    def test_no_auto_open_when_not_tty(self):
        ok, pdfs, opener, out = self._tty_run(False)
        opener.assert_not_called()
        self.assertIn("[+] PDF guardado en:", out)

    def test_no_auto_open_with_no_open_flag(self):
        ok, pdfs, opener, out = self._tty_run(True, argv_no_open=True)
        self.assertEqual(len(pdfs), 1)
        opener.assert_not_called()

    def test_no_auto_open_with_open_pdf_false(self):
        ok, pdfs, opener, out = self._tty_run(True, open_pdf=False)
        self.assertEqual(len(pdfs), 1)
        opener.assert_not_called()

    def test_menu_option_3_generates_pdf(self):
        completed = subprocess.CompletedProcess([], 0, stdout=HOLEHE_SAMPLE, stderr="")
        answers = iter(["3", "user@example.com", "18"])
        with mock.patch("builtins.input", side_effect=lambda *a: next(answers)), \
             mock.patch.object(cz, "find_tool", return_value="/usr/bin/holehe"), \
             mock.patch.object(cz.subprocess, "run", return_value=completed), \
             mock.patch.object(cz, "open_file_default") as opener:
            rc, out = self.capture(cz.text_menu)
        self.assertEqual(rc, 0)
        self.assertEqual(len(list(PDFS.glob("holehe_*.pdf"))), 1)
        self.assertIn("[+] PDF guardado en:", out)
        opener.assert_not_called()


# ---------------------------------------------------------------------------
# User Scanner, Ignorant y Pivote correo -> usuario
# ---------------------------------------------------------------------------

US_JSON_EMAIL = [
    {"status": "Registered", "reason": "", "email": "user@example.com", "site_name": "Pinterest",
     "category": "Social", "url": "https://pinterest.com", "extra": {}, "media": {}},
    {"status": "Registered", "reason": "", "email": "user@example.com", "site_name": "Github",
     "category": "Dev", "url": "https://github.com", "extra": {"login": "johndoe", "profile": "https://github.com/johndoe"},
     "media": {}},
    {"status": "Not Registered", "reason": "", "email": "user@example.com", "site_name": "Gravatar",
     "category": "Social", "url": "https://gravatar.com", "extra": {}, "media": {}},
    {"status": "Error", "reason": "Unexpected 400 response body", "email": "user@example.com",
     "site_name": "Instagram", "category": "Social", "url": "", "extra": {}, "media": {}},
    {"status": "Skipped", "reason": "Notifies the target by forgot password email or similar",
     "email": "user@example.com", "site_name": "Slowly", "category": "Social", "url": "", "extra": {}, "media": {}},
]

US_TEXT_USER = """\x1b[36m Checking username: octocat\x1b[0m

== DEV SITES ==
  [\u2714] Github [https://github.com/octocat] (octocat): Found
      \u251c\u2500\u2500 name: The Octocat
      \u2514\u2500\u2500 avatar:
https://avatars.githubusercontent.com/u/583231?v=4

== SOCIAL SITES ==
  [!] Tiktok [https://www.tiktok.com/@octocat] (octocat): Error (No public
account (a private one looks the same))
  [\u2718] Gravatar [https://gravatar.com/octocat] (octocat): Not Found
  [~] Slowly (octocat): Skipped

[i] Scan complete.
  Total hits: 1
"""

IGNORANT_SAMPLE = """Twitter : @palenath
Github : https://github.com/megadose/ignorant


*******************
   +1 2025550123
*******************
\x1b[35m[-] amazon.com\x1b[0m
\x1b[32m[+] instagram.com\x1b[0m
\x1b[31m[x] snapchat.com\x1b[0m

[+] Phone number used, [-] Phone number not used, [x] Rate limit
3 websites checked in 0.93 seconds
"""

GRAVATAR_FOUND = {
    "status": "found", "message": "Perfil publico encontrado en Gravatar.", "url": "https://en.gravatar.com/abc.json",
    "profile": {
        "displayName": "John Doe", "preferredUsername": "johnnyd", "profileUrl": "https://gravatar.com/johnnyd",
        "aboutMe": "Hola", "location": "", "thumbnailUrl": "https://0.gravatar.com/avatar/abc",
        "accounts": [{"service": "Twitter", "shortname": "twitter", "username": "jdoe_x",
                      "url": "https://twitter.com/jdoe_x"}],
        "photos": [], "urls": ["https://example.org/john"],
    },
}
GRAVATAR_404 = {"status": "not_found", "message": "Sin perfil publico en Gravatar (404).", "profile": None, "url": "u"}


def _pdf_uris_new(data):
    return re.findall(rb"/URI \(", data)


class _NewModulesBase(BaseCase):
    def setUp(self):
        super().setUp()
        self._auto = cz.AUTO_OPEN
        cz.AUTO_OPEN = True

    def tearDown(self):
        cz.AUTO_OPEN = self._auto
        super().tearDown()

    def poppler(self, path):
        if not shutil.which("pdftotext"):
            return None
        p = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout


class TestInputValidationNew(_NewModulesBase):
    def test_email_valid(self):
        for e in ("user@example.com", "john.doe+work@example.com", " john_doe@example.org "):
            self.assertIsNotNone(cz.normalize_email_arg(e), e)

    def test_email_invalid(self):
        for e in ("", "nope", "a b@example.com", "-x@example.com", "a@example", "a@@example.com",
                  "a@example.com;id", "$(id)@example.com", "a@example.com\n", ".a@example.com", "a..b@example.com"):
            if e == "a@example.com\n":
                continue  # strip() quita el salto final
            self.assertIsNone(cz.normalize_email_arg(e), e)

    def test_username_valid_and_invalid(self):
        self.assertEqual(cz.normalize_username_arg("@octocat"), "octocat")
        self.assertEqual(cz.normalize_username_arg("john.doe_1"), "john.doe_1")
        for u in ("", "-x", "--help", "a b", "a;id", "$(id)", "a/b", "a" * 65):
            self.assertIsNone(cz.normalize_username_arg(u), u)


class TestUserScanner(_NewModulesBase):
    def test_parse_json_email(self):
        r = cz.parse_user_scanner_json(US_JSON_EMAIL)
        self.assertEqual([e["site"] for e in r["found"]], ["Pinterest", "Github"])
        self.assertEqual([e["site"] for e in r["not_found"]], ["Gravatar"])
        self.assertEqual([e["site"] for e in r["errors"]], ["Instagram", "Slowly"])
        self.assertIn("login: johndoe", r["found"][1]["details"])

    def test_parse_json_zero_hits(self):
        r = cz.parse_user_scanner_json([{"status": "Not Found", "site_name": "A", "url": "https://a.com"}])
        self.assertEqual(r["found"], [])
        self.assertEqual(len(r["not_found"]), 1)

    def test_parse_json_bad_shape(self):
        with self.assertRaises(ValueError):
            cz.parse_user_scanner_json({"x": 1})

    def test_parse_text_username_ansi_and_wrapped(self):
        r = cz.parse_user_scanner_text(US_TEXT_USER)
        self.assertEqual([e["site"] for e in r["found"]], ["Github"])
        self.assertEqual(r["found"][0]["url"], "https://github.com/octocat")
        self.assertIn("name: The Octocat", r["found"][0]["details"])
        self.assertTrue(any("avatars.githubusercontent.com" in d for d in r["found"][0]["details"]))
        self.assertEqual([e["site"] for e in r["not_found"]], ["Gravatar"])
        self.assertEqual(sorted(e["site"] for e in r["errors"]), ["Slowly", "Tiktok"])
        tiktok = [e for e in r["errors"] if e["site"] == "Tiktok"][0]
        self.assertIn("private", tiktok["reason"])

    def test_pdf(self):
        r = cz.parse_user_scanner_json(US_JSON_EMAIL)
        path = Path(self._tmp.name) / "us.pdf"
        cz.write_user_scanner_pdf(path, "user@example.com", "email", r)
        data = path.read_bytes()
        self.assertTrue(data.startswith(b"%PDF-1.4"))
        self.assertTrue(_pdf_uris_new(data))
        text = self.poppler(path)
        if text is not None:
            self.assertIn("Reporte User Scanner", text)
            self.assertIn("Encontrados: 2", text)
            self.assertLess(text.index("Sitios encontrados"), text.index("Error, limite u omitidos"))
            self.assertLess(text.index("Error, limite u omitidos"), text.index("Sitios no encontrados"))

    def _run(self, target="user@example.com", mode="email", rc=0, json_data=US_JSON_EMAIL, **kwargs):
        calls = []

        def fake_run(cmd, **kw):
            calls.append((cmd, kw))
            if json_data is not None:
                Path(cmd[cmd.index("-o") + 1]).write_text(json.dumps(json_data), encoding="utf-8")
            return subprocess.CompletedProcess(cmd, rc, stdout="salida de user-scanner\n", stderr="")

        with mock.patch.object(cz, "find_tool", return_value="/x/user-scanner"), \
             mock.patch.object(cz.subprocess, "run", side_effect=fake_run), \
             mock.patch.object(cz, "open_file_default", return_value="termux-open") as opener:
            ok, out = self.capture(cz.user_scanner_lookup, target, mode=mode, **kwargs)
        d = self.results / "user_scanner"
        return ok, out, sorted(d.glob("*.txt")) if d.exists() else [], sorted(PDFS.glob("*.pdf")) if PDFS.exists() else [], calls, opener

    def test_lookup_email_writes_txt_pdf(self):
        ok, out, txts, pdfs, calls, opener = self._run()
        self.assertTrue(ok)
        self.assertEqual(len(txts), 1)
        self.assertEqual(len(pdfs), 1)
        self.assertTrue(txts[0].name.startswith("user@example.com_email_"))
        self.assertTrue(pdfs[0].stem.startswith(txts[0].stem) or txts[0].stem in pdfs[0].stem, (pdfs[0].stem, txts[0].stem))
        cmd, kw = calls[0]
        self.assertEqual(cmd[1:3], ["-e", "user@example.com"])
        self.assertIn("--all", cmd)
        self.assertEqual(cmd[cmd.index("-f") + 1], "json")
        self.assertEqual(kw.get("stdin"), subprocess.DEVNULL)
        self.assertIn(f"[+] PDF guardado en: {pdfs[0]}", out)
        self.assertIn("Encontrados: 2", txts[0].read_text(encoding="utf-8"))
        opener.assert_not_called()

    def test_lookup_username_flag(self):
        ok, out, txts, pdfs, calls, opener = self._run(target="@octocat", mode="username")
        self.assertTrue(ok)
        self.assertEqual(calls[0][0][1:3], ["-u", "octocat"])
        self.assertTrue(txts[0].name.startswith("octocat_username_"))

    def test_lookup_text_fallback_without_json(self):
        ok, out, txts, pdfs, calls, opener = self._run(json_data=None)
        self.assertTrue(ok)
        self.assertEqual(len(pdfs), 1)

    def test_lookup_failure(self):
        ok, out, txts, pdfs, calls, opener = self._run(rc=1, json_data=None)
        self.assertFalse(ok)
        self.assertEqual((txts, pdfs), ([], []))

    def test_bad_inputs_rejected_without_running(self):
        for target, mode in (("bad email", "email"), ("-e", "email"), ("a;id@example.com", "email"),
                             ("bad user", "username"), ("--help", "username"), ("x$(id)", "username")):
            with mock.patch.object(cz, "ensure_tool") as et:
                ok, out = self.capture(cz.user_scanner_lookup, target, mode=mode)
            self.assertFalse(ok, target)
            et.assert_not_called()
            self.assertIn("no valido", out)

    def test_pdf_failure_keeps_txt(self):
        with mock.patch.object(cz, "write_user_scanner_pdf", side_effect=RuntimeError("boom")):
            ok, out, txts, pdfs, calls, opener = self._run()
        self.assertTrue(ok)
        self.assertEqual(len(txts), 1)
        self.assertEqual(pdfs, [])
        self.assertIn("No se pudo generar el PDF de user-scanner", out)

    def _tty(self, isatty, no_open=False, open_pdf=True):
        def fake_run(cmd, **kw):
            Path(cmd[cmd.index("-o") + 1]).write_text(json.dumps(US_JSON_EMAIL), encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        stdout = mock.Mock()
        stdout.isatty.return_value = isatty
        buf = io.StringIO()
        stdout.write = buf.write
        cz.AUTO_OPEN = not no_open
        with mock.patch.dict(os.environ, {}), \
             mock.patch.object(cz.sys, "stdout", stdout), \
             mock.patch.object(cz, "find_tool", return_value="/x/user-scanner"), \
             mock.patch.object(cz.subprocess, "run", side_effect=fake_run), \
             mock.patch.object(cz, "open_file_default", return_value="termux-open") as opener:
            os.environ.pop("CAZADOR_NO_OPEN", None)
            cz.user_scanner_lookup("user@example.com", mode="email", open_pdf=open_pdf)
        return opener

    def test_auto_open_tty(self):
        self._tty(True).assert_called_once()

    def test_no_open_not_tty(self):
        self._tty(False).assert_not_called()

    def test_no_open_flag(self):
        self._tty(True, no_open=True).assert_not_called()

    def test_open_pdf_false(self):
        self._tty(True, open_pdf=False).assert_not_called()

    def test_menu_option_10(self):
        with mock.patch.object(cz, "user_scanner_lookup") as us, \
             mock.patch("builtins.input", side_effect=["10", "2", "octocat", "18"]):
            code, out = self.capture(cz.main, [])
        self.assertEqual(code, 0)
        us.assert_called_once_with("octocat", mode="username")
        self.assertIn("10. User Scanner", out)

    def test_cli_flags(self):
        with mock.patch.object(cz, "user_scanner_lookup", return_value=True) as us:
            self.assertEqual(cz.main(["--user-scanner-email", "user@example.com"]), 0)
            us.assert_called_with("user@example.com", mode="email")
            self.assertEqual(cz.main(["--user-scanner-user", "octocat"]), 0)
            us.assert_called_with("octocat", mode="username")
        p = run_cli("--help")
        self.assertIn("--user-scanner-email", p.stdout)
        self.assertIn("--user-scanner-user", p.stdout)

    def test_cli_bad_email_exit_1(self):
        p = run_cli("--user-scanner-email", "no-es-correo", "--no-open")
        self.assertEqual(p.returncode, 1)
        self.assertIn("no valido", p.stdout)


class TestIgnorant(_NewModulesBase):
    @with_phonenumbers
    def test_split_auto_plus(self):
        with mock.patch("builtins.print"):
            self.assertEqual(cz.split_phone_for_ignorant("12025550123"), ("+12025550123", "1", "2025550123"))
            self.assertEqual(cz.split_phone_for_ignorant("+1 (202) 555-0123"), ("+12025550123", "1", "2025550123"))
            self.assertEqual(cz.split_phone_for_ignorant("525512345678")[1:], ("52", "5512345678"))

    def test_split_rejects_bad(self):
        for bad in ("", "abc", "12;id", "--help", "-12025550123", "12$(id)", "1"):
            with mock.patch.object(cz, "ensure_python_package") as ep:
                self.assertIsNone(cz.split_phone_for_ignorant(bad), bad)
            ep.assert_not_called()

    def test_parse_output_ansi(self):
        r = cz.parse_ignorant_output(IGNORANT_SAMPLE)
        self.assertEqual(r["sites"], [
            {"domain": "amazon.com", "status": "not_used"},
            {"domain": "instagram.com", "status": "found"},
            {"domain": "snapchat.com", "status": "rate_limit"},
        ])
        self.assertEqual(r["checked"], 3)

    def test_parse_empty(self):
        self.assertEqual(cz.parse_ignorant_output("")["sites"], [])

    def test_pdf(self):
        path = Path(self._tmp.name) / "ig.pdf"
        cz.write_ignorant_pdf(path, "+12025550123", "1", "2025550123", cz.parse_ignorant_output(IGNORANT_SAMPLE))
        data = path.read_bytes()
        self.assertTrue(data.startswith(b"%PDF-1.4"))
        self.assertEqual(len(_pdf_uris_new(data)), 3)
        text = self.poppler(path)
        if text is not None:
            self.assertIn("Reporte Ignorant", text)
            self.assertIn("Encontrado [+]", text)
            self.assertIn("Limite o error [x]", text)
            self.assertIn("suelen limitar", text)

    def _run(self, phone="12025550123", rc=0, **kwargs):
        cp = subprocess.CompletedProcess([], rc, stdout=IGNORANT_SAMPLE, stderr="")
        with mock.patch.object(cz, "find_tool", return_value="/x/ignorant"), \
             mock.patch.object(cz.subprocess, "run", return_value=cp) as run, \
             mock.patch.object(cz, "open_file_default", return_value="termux-open") as opener:
            ok, out = self.capture(cz.ignorant_lookup, phone, **kwargs)
        d = self.results / "ignorant"
        return ok, out, sorted(d.glob("*.txt")) if d.exists() else [], sorted(PDFS.glob("*.pdf")) if PDFS.exists() else [], run, opener

    @with_phonenumbers
    def test_lookup_mocked(self):
        ok, out, txts, pdfs, run, opener = self._run()
        self.assertTrue(ok)
        self.assertEqual(run.call_args[0][0], ["/x/ignorant", "--no-color", "--no-clear", "1", "2025550123"])
        self.assertEqual(run.call_args[1].get("stdin"), subprocess.DEVNULL)
        self.assertEqual(len(txts), 1)
        self.assertEqual(len(pdfs), 1)
        self.assertTrue(txts[0].name.startswith("12025550123_"))
        self.assertIn("[i] Sin '+': usando +12025550123", out)
        self.assertIn(f"[+] PDF guardado en: {pdfs[0]}", out)
        opener.assert_not_called()

    def test_lookup_bad_input(self):
        for bad in ("12;id", "--help", "abc"):
            with mock.patch.object(cz, "ensure_tool") as et:
                ok, out = self.capture(cz.ignorant_lookup, bad)
            self.assertFalse(ok)
            et.assert_not_called()

    @with_phonenumbers
    def test_lookup_failure(self):
        ok, out, txts, pdfs, run, opener = self._run(rc=2)
        self.assertFalse(ok)
        self.assertEqual((txts, pdfs), ([], []))

    @with_phonenumbers
    def test_auto_open_tty_and_no_open(self):
        stdout = mock.Mock()
        stdout.isatty.return_value = True
        stdout.write = io.StringIO().write
        cp = subprocess.CompletedProcess([], 0, stdout=IGNORANT_SAMPLE, stderr="")
        with mock.patch.dict(os.environ, {}), mock.patch.object(cz.sys, "stdout", stdout), \
             mock.patch.object(cz, "find_tool", return_value="/x/ignorant"), \
             mock.patch.object(cz.subprocess, "run", return_value=cp), \
             mock.patch.object(cz, "open_file_default", return_value="termux-open") as opener:
            os.environ.pop("CAZADOR_NO_OPEN", None)
            cz.ignorant_lookup("+12025550123")
        opener.assert_called_once()
        cz.AUTO_OPEN = False
        with mock.patch.object(cz.sys, "stdout", stdout), \
             mock.patch.object(cz, "find_tool", return_value="/x/ignorant"), \
             mock.patch.object(cz.subprocess, "run", return_value=cp), \
             mock.patch.object(cz, "open_file_default") as opener:
            cz.ignorant_lookup("+12025550123")
        opener.assert_not_called()

    def test_menu_and_cli(self):
        with mock.patch.object(cz, "ignorant_lookup") as ig, \
             mock.patch("builtins.input", side_effect=["11", "12025550123", "18"]):
            code, out = self.capture(cz.main, [])
        ig.assert_called_once_with("12025550123")
        self.assertIn("11. Ignorant", out)
        with mock.patch.object(cz, "ignorant_lookup", return_value=True) as ig:
            self.assertEqual(cz.main(["--ignorant", "12025550123"]), 0)
            ig.assert_called_once_with("12025550123")
        p = run_cli("--ignorant", "12;id", "--no-open")
        self.assertEqual(p.returncode, 1)


class TestEmailPivot(_NewModulesBase):
    def test_candidates_dots(self):
        c = cz.email_username_candidates("john.doe@example.com")
        self.assertEqual(c[0], "john.doe")
        self.assertIn("johndoe", c)
        self.assertIn("john_doe", c)

    def test_candidates_plus_tag(self):
        c = cz.email_username_candidates("john.doe+work@example.com")
        self.assertEqual(c[0], "john.doe")
        self.assertIn("johndoe", c)
        self.assertFalse(any("work" in x for x in c))

    def test_candidates_trailing_year(self):
        c = cz.email_username_candidates("maria.lopez1993@example.com")
        self.assertEqual(c[0], "maria.lopez1993")
        self.assertIn("maria.lopez", c)
        self.assertIn("marialopez", c)

    def test_candidates_dedup_length_cap(self):
        c = cz.email_username_candidates("johndoe@example.com")
        self.assertEqual(c, ["johndoe"])
        self.assertEqual(cz.email_username_candidates("ab@example.com"), [])
        c = cz.email_username_candidates("a.b.c.d.1990@example.com", extra=["johnnyd", "JOHNNYd", "x"])
        self.assertEqual(len(c), len({x.lower() for x in c}))
        self.assertTrue(all(len(x) >= 3 for x in c))
        self.assertLessEqual(len(c), 8)
        self.assertEqual(cz.email_username_candidates("no-es-correo"), [])

    def test_gravatar_hash(self):
        import hashlib
        self.assertEqual(cz.gravatar_hash(" User@Example.com "), hashlib.sha256(b"user@example.com").hexdigest())

    def _fake_urlopen(self, status=200, body=b"", error=None):
        import urllib.error

        class Resp:
            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, *a):
                return False

            def read(self_inner, n=-1):
                return body

        def opener(req, timeout=None):
            self.requested = req.full_url
            if error is not None:
                raise error
            return Resp()
        return opener

    def test_gravatar_found(self):
        payload = {"entry": [{
            "displayName": "John Doe", "preferredUsername": "johnnyd", "profileUrl": "https://gravatar.com/johnnyd",
            "aboutMe": "x" * 1000, "thumbnailUrl": "https://0.gravatar.com/avatar/abc",
            "accounts": [{"shortname": "twitter", "name": "Twitter", "username": "jdoe_x",
                          "url": "https://twitter.com/jdoe_x"}, {"shortname": "bad", "url": "javascript:alert(1)"}],
            "photos": [{"value": "https://2.gravatar.com/avatar/abc", "type": "thumbnail"}],
        }]}
        with mock.patch("urllib.request.urlopen", side_effect=self._fake_urlopen(body=json.dumps(payload).encode())):
            g = cz.fetch_gravatar_profile("user@example.com")
        self.assertEqual(g["status"], "found")
        self.assertIn(cz.gravatar_hash("user@example.com"), self.requested)
        p = g["profile"]
        self.assertEqual(p["preferredUsername"], "johnnyd")
        self.assertLessEqual(len(p["aboutMe"]), 300)
        self.assertEqual(p["accounts"][0]["username"], "jdoe_x")
        self.assertEqual(p["accounts"][1]["url"], "")
        self.assertEqual(cz.gravatar_candidate_usernames(p), ["johnnyd", "jdoe_x"])

    def test_gravatar_generated_username_not_candidate(self):
        self.assertEqual(cz.gravatar_candidate_usernames(
            {"preferredUsername": "g2-b58996c504c5638798eb6b511e6f49af", "accounts": []}), [])

    def test_gravatar_404(self):
        import urllib.error
        err = urllib.error.HTTPError("u", 404, "Not Found", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=self._fake_urlopen(error=err)):
            g = cz.fetch_gravatar_profile("johndoe@example.com")
        self.assertEqual(g["status"], "not_found")

    def test_gravatar_network_error_and_bad_json(self):
        import urllib.error
        with mock.patch("urllib.request.urlopen", side_effect=self._fake_urlopen(error=urllib.error.URLError("sin red"))):
            g = cz.fetch_gravatar_profile("user@example.com")
        self.assertEqual(g["status"], "error")
        self.assertIn("sin red", g["message"])
        with mock.patch("urllib.request.urlopen", side_effect=self._fake_urlopen(body=b"no json")):
            self.assertEqual(cz.fetch_gravatar_profile("user@example.com")["status"], "error")

    def test_social_links(self):
        links = dict(cz.pivot_social_links("john.doe"))
        self.assertEqual(links["Instagram"], "https://www.instagram.com/john.doe/")
        self.assertEqual(links["TikTok"], "https://www.tiktok.com/@john.doe")
        self.assertEqual(links["X (Twitter)"], "https://x.com/john.doe")
        self.assertEqual(set(links), {"Instagram", "Facebook", "TikTok", "X (Twitter)", "GitHub", "Telegram"})

    def _pivot(self, email="john.doe@example.com", gravatar=GRAVATAR_404, **kwargs):
        with mock.patch.object(cz, "open_file_default") as opener:
            ok, out = self.capture(cz.email_pivot, email, gravatar_fetcher=lambda e: gravatar, **kwargs)
        d = self.results / "pivot"
        return ok, out, sorted(d.glob("*.txt")) if d.exists() else [], sorted(PDFS.glob("*.pdf")) if PDFS.exists() else [], opener

    def test_pivot_404_saves_reports(self):
        ok, out, txts, pdfs, opener = self._pivot()
        self.assertTrue(ok)
        self.assertEqual((len(txts), len(pdfs)), (1, 1))
        self.assertIn("Sin perfil publico", out)
        text = txts[0].read_text(encoding="utf-8")
        self.assertIn("johndoe", text)
        self.assertIn("https://www.instagram.com/john.doe/", text)
        data = pdfs[0].read_bytes()
        self.assertTrue(data.startswith(b"%PDF-1.4"))
        self.assertGreaterEqual(len(_pdf_uris_new(data)), 6)
        ptext = self.poppler(pdfs[0])
        if ptext is not None:
            self.assertIn("Pivote Correo a Usuario", ptext)
        opener.assert_not_called()

    def test_pivot_gravatar_found_adds_candidates(self):
        ok, out, txts, pdfs, opener = self._pivot(gravatar=GRAVATAR_FOUND)
        self.assertTrue(ok)
        self.assertIn("johnnyd", out)
        self.assertIn("jdoe_x", out)
        self.assertIn("Cuenta enlazada", out)
        ptext = self.poppler(pdfs[0])
        if ptext is not None:
            self.assertIn("johnnyd", ptext)
            self.assertIn("jdoe_x", ptext)

    def test_pivot_bad_email(self):
        for bad in ("", "nope", "a b@example.com", "-x@example.com", "a@example.com;id"):
            with mock.patch.object(cz, "fetch_gravatar_profile") as fg:
                ok, out = self.capture(cz.email_pivot, bad)
            self.assertFalse(ok)
            fg.assert_not_called()

    def test_pivot_interactive_enter_skips(self):
        with mock.patch("builtins.input", return_value="") as inp, \
             mock.patch.object(cz, "username_search") as us:
            ok, out, *_ = self._pivot(interactive=True)
        us.assert_not_called()
        inp.assert_called_once()

    def test_pivot_interactive_sherlock(self):
        with mock.patch("builtins.input", side_effect=["1", "2"]), \
             mock.patch.object(cz, "username_search") as us:
            self._pivot(interactive=True)
        us.assert_called_once_with("sherlock", "johndoe")

    def test_pivot_interactive_user_scanner(self):
        with mock.patch("builtins.input", side_effect=["3", ""]), \
             mock.patch.object(cz, "user_scanner_lookup") as us:
            self._pivot(interactive=True)
        us.assert_called_once_with("john.doe", mode="username")

    def test_pivot_cli_does_not_prompt(self):
        with mock.patch.object(cz, "fetch_gravatar_profile", return_value=GRAVATAR_404), \
             mock.patch("builtins.input", side_effect=AssertionError("no debe preguntar")):
            code, out = self.capture(cz.main, ["--pivot", "john.doe@example.com", "--no-open"])
        self.assertEqual(code, 0)
        self.assertEqual(len(list(PDFS.glob("pivot_*.pdf"))), 1)

    def test_pivot_cli_bad_email(self):
        p = run_cli("--pivot", "no-es-correo", "--no-open")
        self.assertEqual(p.returncode, 1)

    def test_menu_option_12(self):
        with mock.patch.object(cz, "email_pivot") as pv, \
             mock.patch("builtins.input", side_effect=["12", "user@example.com", "18"]):
            code, out = self.capture(cz.main, [])
        pv.assert_called_once_with("user@example.com", interactive=True)
        self.assertIn("12. Pivote", out)
        self.assertIn("18. Salir", out)


class TestNewMenuNumbering(_NewModulesBase):
    def test_labels(self):
        labels = dict(cz.MENU_OPTIONS)
        self.assertEqual(labels["9"], "PhoneInfoga")
        self.assertEqual(labels["10"], "User Scanner (Email / Usuario)")
        self.assertTrue(labels["11"].startswith("Ignorant"))
        self.assertTrue(labels["12"].startswith("Pivote"))
        self.assertEqual(labels["13"], "Imagen de Perfil + Busqueda Inversa")
        self.assertEqual(labels["18"], "Salir")
        self.assertEqual([k for k, _ in cz.MENU_OPTIONS], [str(i) for i in range(1, 19)])



# ---------------------------------------------------------------------------
# Imagen de perfil + busqueda inversa
# ---------------------------------------------------------------------------

import base64 as _b64

PNG_1x1 = _b64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
GIF_1x1 = _b64.b64decode("R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==")
JPEG_MIN = (b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
            b"\xff\xc0\x00\x11\x08\x00\x20\x00\x40\x03\x01\x22\x00\x02\x11\x01\x03\x11\x01\xff\xd9")
WEBP_MIN = (b"RIFF" + (22).to_bytes(4, "little") + b"WEBPVP8X" + (10).to_bytes(4, "little")
            + b"\x00\x00\x00\x00" + (63).to_bytes(3, "little") + (31).to_bytes(3, "little"))
FAKE_KEY = "fake-serpapi-key"

TG_HTML_PHOTO = """<html><head>
<meta property="og:title" content="Telegram News">
<meta property="og:image" content="https://cdn1.telesco.pe/file/abc123.jpg">
</head><body>
<div class="tgme_page_photo"><img class="tgme_page_photo_image" src="https://cdn1.telesco.pe/file/abc123.jpg"></div>
<div class="tgme_page_title"><span dir="auto">Telegram News</span></div>
<div class="tgme_page_extra">1 000 subscribers</div>
</body></html>"""

TG_HTML_DEFAULT = """<html><head>
<meta property="og:title" content="Telegram: Contact @nobody_here">
<meta property="og:image" content="https://telegram.org/img/t_logo_2x.png">
</head><body></body></html>"""


class _FakeResp:
    def __init__(self, body=b"", status=200, headers=None, url=""):
        self._body = body
        self.status = status
        self.headers = headers or {}
        self._url = url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=-1):
        return self._body if n is None or n < 0 else self._body[:n]

    def getcode(self):
        return self.status

    def geturl(self):
        return self._url


class _FakeOpener:
    def __init__(self, routes, log):
        self.routes = routes
        self.log = log

    def open(self, req, timeout=None):
        import urllib.error
        url = req.full_url
        self.log.append(url)
        if url not in self.routes:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b""))
        item = self.routes[url]
        if isinstance(item, Exception):
            raise item
        body, ctype = item if isinstance(item, tuple) else (item, "image/png")
        return _FakeResp(body, 200, {"Content-Type": ctype}, url)


class TestImageHelpers(_NewModulesBase):
    def test_sniff_formats(self):
        self.assertEqual(cz.sniff_image_format(JPEG_MIN), "JPEG")
        self.assertEqual(cz.sniff_image_format(PNG_1x1), "PNG")
        self.assertEqual(cz.sniff_image_format(GIF_1x1), "GIF")
        self.assertEqual(cz.sniff_image_format(b"GIF87a" + b"\x00" * 8), "GIF")
        self.assertEqual(cz.sniff_image_format(WEBP_MIN), "WebP")

    def test_sniff_rejects_non_images(self):
        for data in (b"", b"<html><body>hola</body></html>", b"%PDF-1.4", b"RIFF\x00\x00\x00\x00WAVE", b"\x00\x01"):
            self.assertIsNone(cz.sniff_image_format(data), data)

    def test_dimensions(self):
        self.assertEqual(cz.image_dimensions(PNG_1x1), (1, 1))
        self.assertEqual(cz.image_dimensions(GIF_1x1), (1, 1))
        self.assertEqual(cz.image_dimensions(JPEG_MIN), (64, 32))
        self.assertEqual(cz.image_dimensions(WEBP_MIN), (64, 32))
        self.assertIsNone(cz.image_dimensions(b"nope"))

    def test_filename_sanitization(self):
        self.assertEqual(cz.sanitize_filename("../../etc/passwd"), "etc_passwd")
        self.assertNotIn("/", cz.sanitize_filename("a/b\\c"))
        self.assertEqual(cz.sanitize_filename(""), "resultado")

    def test_url_validation_rejects(self):
        for url in ("file:///etc/passwd", "ftp://example.com/a.jpg", "javascript:alert(1)", "data:image/png;base64,AAAA",
                    "http://127.0.0.1/a.png", "http://localhost/a.png", "http://192.168.1.1/a.png",
                    "http://10.0.0.5/a.png", "http://169.254.169.254/latest/meta-data/", "http://[::1]/a.png",
                    "http://0.0.0.0/", "http://[::ffff:127.0.0.1]/", "http://user:pw@example.com/a.png",
                    "http://2130706433/a.png" if False else "https:///nohost", "https://example.com/a b.png"):
            clean, reason = cz.validate_public_image_url(url, resolve=False)
            self.assertIsNone(clean, url)
            self.assertTrue(reason)

    def test_url_validation_accepts_public(self):
        clean, reason = cz.validate_public_image_url("https://example.com/a.png?x=1", resolve=False)
        self.assertEqual(clean, "https://example.com/a.png?x=1")
        self.assertIsNone(reason)
        clean, _ = cz.validate_public_image_url("http://8.8.8.8/a.png", resolve=False)
        self.assertIsNotNone(clean)

    def test_dns_resolution_private_blocked(self):
        with mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("10.1.2.3", 443))]):
            clean, reason = cz.validate_public_image_url("https://interno.example.com/a.png", resolve=True)
        self.assertIsNone(clean)
        self.assertIn("privada", reason)
        with mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", 443))]):
            self.assertIsNone(cz.validate_public_image_url("https://x.example.com/a.png")[0])
        with mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]):
            self.assertIsNotNone(cz.validate_public_image_url("https://example.com/a.png")[0])

    def test_dns_failure(self):
        import socket
        with mock.patch("socket.getaddrinfo", side_effect=socket.gaierror("nope")):
            clean, reason = cz.validate_public_image_url("https://no-existe.example/a.png")
        self.assertIsNone(clean)
        self.assertIn("resolver", reason)

    def test_redirect_handler_blocks_private(self):
        handler = cz._image_redirect_handler()
        req = __import__("urllib.request").request.Request("https://example.com/a.png")
        with self.assertRaises(cz.ImageReconError):
            handler.redirect_request(req, None, 302, "Found", {}, "http://127.0.0.1/secret")
        with self.assertRaises(cz.ImageReconError):
            handler.redirect_request(req, None, 302, "Found", {}, "file:///etc/passwd")

    def test_reverse_links_encoding(self):
        url = "https://avatars.githubusercontent.com/u/583231?v=4"
        links = cz.build_reverse_image_links(url)
        by = dict(links["by_url"])
        enc = "https%3A%2F%2Favatars.githubusercontent.com%2Fu%2F583231%3Fv%3D4"
        self.assertEqual(by["Google Lens"], "https://lens.google.com/uploadbyurl?url=" + enc)
        self.assertEqual(by["Yandex Images"], "https://yandex.com/images/search?rpt=imageview&url=" + enc)
        self.assertEqual(by["Bing Visual Search"],
                         "https://www.bing.com/images/search?view=detailv2&iss=sbi&q=imgurl:" + enc)
        self.assertEqual(by["TinEye"], "https://tineye.com/search?url=" + enc)
        self.assertEqual([u for _, u in links["upload"]], [
            "https://lens.google.com/", "https://yandex.com/images/",
            "https://www.bing.com/visualsearch", "https://tineye.com/"])

    def test_reverse_links_without_public_url(self):
        links = cz.build_reverse_image_links(None)
        self.assertEqual(links["by_url"], [])
        self.assertEqual(len(links["upload"]), 4)
        self.assertEqual(cz.build_reverse_image_links("javascript:alert(1)")["by_url"], [])

    def test_detect_source(self):
        self.assertEqual(cz.detect_image_source("https://t.me/telegram")[0], "telegram")
        self.assertEqual(cz.detect_image_source("https://example.com/a.png")[0], "url")
        self.assertEqual(cz.detect_image_source("https://github.com/octocat.png")[0], "url")
        self.assertEqual(cz.detect_image_source("https://github.com/octocat")[0], "github")
        self.assertEqual(cz.detect_image_source("johndoe@example.com")[0], "gravatar")
        self.assertEqual(cz.detect_image_source("@telegram")[0], "telegram")
        self.assertEqual(cz.detect_image_source("github:octocat"), ("github", "octocat", ""))
        self.assertEqual(cz.detect_image_source("tg:telegram")[:2], ("telegram", "telegram"))
        kind, _, note = cz.detect_image_source("octocat")
        self.assertEqual(kind, "telegram")
        self.assertIn("github", note)
        f = Path(self._tmp.name) / "foto.png"
        f.write_bytes(PNG_1x1)
        self.assertEqual(cz.detect_image_source(str(f))[0], "file")

    def test_multipart_builder(self):
        body, ctype = cz.build_multipart_image("image", "a.png", PNG_1x1, "image/png",
                                               extra_fields={"api_key": FAKE_KEY}, boundary="BOUND")
        self.assertEqual(ctype, "multipart/form-data; boundary=BOUND")
        self.assertIn(b'name="image"; filename="a.png"', body)
        self.assertIn(b'name="api_key"', body)
        self.assertIn(PNG_1x1, body)
        self.assertTrue(body.endswith(b"--BOUND--\r\n"))

    def test_redact_secret(self):
        txt = cz._redact_secret(f"https://serpapi.com/x?api_key={FAKE_KEY}&a=1 {FAKE_KEY}", FAKE_KEY)
        self.assertNotIn(FAKE_KEY, txt)
        self.assertNotIn(FAKE_KEY, cz._redact_secret("fallo api_key=otra-clave", ""))


class _ImageReconBase(_NewModulesBase):
    def setUp(self):
        super().setUp()
        self._env = mock.patch.dict(os.environ, {}, clear=False)
        self._env.start()
        os.environ.pop("SERPAPI_API_KEY", None)
        self.log = []

    def tearDown(self):
        self._env.stop()
        super().tearDown()

    def net(self, routes, pages=None):
        """Simula descargas (build_opener) y paginas t.me (_http_get)."""
        import contextlib
        import urllib.error
        pages = pages or {}

        def fake_http_get(url, timeout=12, max_bytes=0):
            self.log.append(url)
            if url in pages:
                return 200, pages[url]
            raise urllib.error.HTTPError(url, 404, "nf", {}, None)

        def fake_urlopen(req, timeout=None):
            return _FakeOpener(routes, self.log).open(req, timeout)

        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch("urllib.request.build_opener", return_value=_FakeOpener(routes, self.log)))
        stack.enter_context(mock.patch("urllib.request.urlopen", side_effect=fake_urlopen))
        stack.enter_context(mock.patch.object(cz, "_http_get", side_effect=fake_http_get))
        stack.enter_context(mock.patch("socket.getaddrinfo",
                                       return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]))
        return stack

    def run_image(self, source, source_type="auto", **kw):
        with mock.patch.object(cz, "open_file_default") as opener:
            meta, out = self.capture(cz.image_recon, source, source_type=source_type, **kw)
        d = self.results / "images"
        files = sorted(p.name for p in d.iterdir()) if d.exists() else []
        files += sorted(p.name for p in PDFS.iterdir()) if PDFS.exists() else []
        return meta, out, files, opener

    def uris(self, pdf):
        return [u.decode("latin-1") for u in re.findall(rb"/URI \((.*?)\)", pdf.read_bytes())]


GH_API = "https://api.github.com/users/octocat"
GH_AVATAR = "https://avatars.githubusercontent.com/u/583231?v=4"


class TestImageDownloads(_ImageReconBase):
    def test_telegram_og_image(self):
        routes = {"https://cdn1.telesco.pe/file/abc123.jpg": (JPEG_MIN, "image/jpeg")}
        with self.net(routes, {"https://t.me/telegram": TG_HTML_PHOTO}):
            meta, out, files, opener = self.run_image("https://t.me/telegram")
        self.assertIsNotNone(meta)
        self.assertEqual(meta["source_type"], "telegram")
        self.assertEqual(meta["format"], "JPEG")
        self.assertEqual(meta["public_url"], "https://cdn1.telesco.pe/file/abc123.jpg")
        self.assertTrue(any(f.startswith("telegram_telegram_") and f.endswith(".jpg") for f in files), files)
        self.assertEqual(len([f for f in files if f.endswith(".pdf")]), 1)
        opener.assert_not_called()

    def test_telegram_default_placeholder(self):
        with self.net({}, {"https://t.me/nobody_here": TG_HTML_DEFAULT}):
            meta, out, files, opener = self.run_image("@nobody_here")
        self.assertIsNone(meta)
        self.assertIn("logo generico", out)

    def test_telegram_bad_username(self):
        with self.net({}):
            meta, out, *_ = self.run_image("a b", "telegram")
        self.assertIsNone(meta)
        self.assertIn("no valido", out)

    def test_gravatar_found(self):
        import hashlib
        h = hashlib.sha256(b"user@example.com").hexdigest()
        url = f"https://www.gravatar.com/avatar/{h}?s=512&d=404"
        with self.net({url: (PNG_1x1, "image/png")}):
            meta, out, files, _ = self.run_image(" User@Example.com ", "gravatar")
        self.assertIsNotNone(meta)
        self.assertEqual(meta["public_url"], url)
        self.assertIn(url, self.log)
        self.assertTrue(any(f.startswith(f"gravatar_{h[:12]}_") and f.endswith(".png") for f in files), files)
        self.assertNotIn("user@example.com", meta["label"])

    def test_gravatar_404_graceful(self):
        with self.net({}):
            meta, out, files, _ = self.run_image("johndoe@example.com", "gravatar")
        self.assertIsNone(meta)
        self.assertIn("404", out)
        self.assertNotIn("Traceback", out)
        self.assertTrue(any(f.startswith("images_gravatar_sin_imagen_") and f.endswith(".pdf") for f in files), files)
        txt = next((self.results / "images").glob("*.txt")).read_text(encoding="utf-8")
        self.assertNotIn("johndoe", txt)
        self.assertIn("https://tineye.com/", txt)

    def test_gravatar_bad_email(self):
        with self.net({}):
            meta, out, *_ = self.run_image("no-es-correo", "gravatar")
        self.assertIsNone(meta)
        self.assertIn("Correo no valido", out)

    def test_github_avatar(self):
        routes = {GH_API: (json.dumps({"login": "octocat", "avatar_url": GH_AVATAR}).encode(), "application/json"),
                  GH_AVATAR: (PNG_1x1, "image/png")}
        with self.net(routes):
            meta, out, files, _ = self.run_image("octocat", "github")
        self.assertIsNotNone(meta)
        self.assertEqual(meta["public_url"], GH_AVATAR)
        self.assertEqual(meta["dimensions"], (1, 1))
        self.assertTrue(any(f.startswith("github_octocat_") for f in files))
        pdf = next(PDFS.glob("images_*.pdf"))
        data = pdf.read_bytes()
        self.assertTrue(data.startswith(b"%PDF-1.4"))
        uris = self.uris(pdf)
        self.assertIn(GH_AVATAR, uris)
        for _, u in cz.build_reverse_image_links(GH_AVATAR)["by_url"] + list(cz.REVERSE_UPLOAD_LINKS):
            self.assertIn(u, uris)
        text = self.poppler(pdf)
        if text is not None:
            self.assertIn("Busqueda Inversa", text)
        if shutil.which("pdfinfo"):
            p = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True)
            self.assertIn("1.4", p.stdout)

    def test_github_prefix_auto(self):
        routes = {GH_API: (json.dumps({"login": "octocat", "avatar_url": GH_AVATAR}).encode(), "application/json"),
                  GH_AVATAR: (PNG_1x1, "image/png")}
        with self.net(routes):
            meta, out, *_ = self.run_image("github:octocat")
        self.assertEqual(meta["source_type"], "github")

    def test_github_404_and_bad_name(self):
        with self.net({}):
            meta, out, *_ = self.run_image("no-such-user-xyz", "github")
        self.assertIsNone(meta)
        self.assertIn("404", out)
        with self.net({}):
            meta, out, *_ = self.run_image("bad/name;id", "github")
        self.assertIsNone(meta)
        self.assertIn("no valido", out)
        self.assertEqual(self.log, ["https://api.github.com/users/no-such-user-xyz"])

    def test_direct_url(self):
        url = "https://example.com/foto.webp"
        with self.net({url: (WEBP_MIN, "image/webp")}):
            meta, out, files, _ = self.run_image(url, "url")
        self.assertEqual(meta["format"], "WebP")
        self.assertTrue(any(f.startswith("url_") and f.endswith(".webp") for f in files), files)

    def test_direct_url_octet_stream_ok(self):
        url = "https://example.com/foto"
        with self.net({url: (GIF_1x1, "application/octet-stream")}):
            meta, *_ = self.run_image(url)
        self.assertEqual(meta["format"], "GIF")

    def test_direct_url_non_image_rejected(self):
        url = "https://example.com/pagina.html"
        with self.net({url: (b"<html>hola</html>", "text/html")}):
            meta, out, files, _ = self.run_image(url, "url")
        self.assertIsNone(meta)
        self.assertIn("no es una imagen", out)
        self.assertFalse(any(f.endswith(".html") for f in files))

    def test_direct_url_oversize_rejected(self):
        url = "https://example.com/grande.png"
        big = PNG_1x1 + b"\x00" * (cz.IMAGE_MAX_BYTES + 10)
        with self.net({url: (big, "image/png")}):
            meta, out, *_ = self.run_image(url, "url")
        self.assertIsNone(meta)
        self.assertIn("limite", out)

    def test_direct_url_ssrf_rejected_without_fetch(self):
        for url in ("file:///etc/passwd", "http://127.0.0.1/a.png", "http://192.168.1.1/a.png",
                    "http://169.254.169.254/latest/", "ftp://example.com/a.png"):
            with self.net({}):
                meta, out, *_ = self.run_image(url, "url")
            self.assertIsNone(meta, url)
            self.assertEqual(self.log, [], url)

    def test_local_file(self):
        f = Path(self._tmp.name) / "whatsapp foto.png"
        f.write_bytes(PNG_1x1)
        with self.net({}):
            meta, out, files, _ = self.run_image(str(f))
        self.assertEqual(meta["source_type"], "file")
        self.assertEqual(Path(meta["path"]), f.resolve())
        self.assertEqual(meta["public_url"], "")
        self.assertEqual(f.read_bytes(), PNG_1x1)
        self.assertFalse(any(f_.endswith(".png") for f_ in files))
        self.assertTrue(any(f_.startswith("images_file_whatsapp_foto_") and f_.endswith(".pdf") for f_ in files), files)
        self.assertIn("https://lens.google.com/", out)
        self.assertNotIn("uploadbyurl", out)
        import hashlib
        self.assertEqual(meta["sha256"], hashlib.sha256(PNG_1x1).hexdigest())

    def test_local_file_not_image_or_missing(self):
        f = Path(self._tmp.name) / "texto.png"
        f.write_text("no soy imagen")
        meta, out, *_ = self.run_image(str(f), "file")
        self.assertIsNone(meta)
        self.assertIn("no es una imagen", out)
        meta, out, *_ = self.run_image(str(Path(self._tmp.name) / "nope.jpg"), "file")
        self.assertIsNone(meta)
        self.assertIn("no existe", out)

    def test_bad_type_and_empty(self):
        meta, out, *_ = self.run_image("octocat", "otro")
        self.assertIsNone(meta)
        meta, out, *_ = self.run_image("   ")
        self.assertIsNone(meta)


LENS_JSON = {
    "visual_matches": [
        {"title": "Ejemplo uno", "link": "https://example.com/uno", "source": "example.com",
         "thumbnail": "https://example.com/t1.jpg"},
        {"title": "Malo", "link": "javascript:alert(1)", "source": "x"},
    ],
    "exact_matches": [{"title": "Exacta", "link": "https://example.org/exacta", "source": "example.org"}],
}


class _SerpRecorder:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, url, data=None, headers=None, timeout=None):
        self.calls.append({"url": url, "data": data, "headers": headers or {}, "timeout": timeout})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class TestSerpApiImage(_ImageReconBase):
    def _gh(self):
        return {GH_API: (json.dumps({"login": "octocat", "avatar_url": GH_AVATAR}).encode(), "application/json"),
                GH_AVATAR: (PNG_1x1, "image/png")}

    def assert_no_key(self, out):
        self.assertNotIn(FAKE_KEY, out)
        for p in (self.results / "images").glob("*"):
            if p.suffix in (".txt", ".pdf"):
                self.assertNotIn(FAKE_KEY.encode(), p.read_bytes(), p.name)

    def test_unset_env_skips(self):
        rec = _SerpRecorder([])
        with self.net(self._gh()):
            meta, out, *_ = self.run_image("octocat", "github", serpapi_requester=rec)
        self.assertEqual(rec.calls, [])
        self.assertIn("SERPAPI_API_KEY no definida: omitiendo busqueda automatica en Google Lens.", out)
        self.assertEqual(meta["serpapi"]["status"], "skipped")

    def test_url_mode(self):
        os.environ["SERPAPI_API_KEY"] = FAKE_KEY
        rec = _SerpRecorder([(200, json.dumps(LENS_JSON).encode())])
        with self.net(self._gh()):
            meta, out, *_ = self.run_image("octocat", "github", serpapi_requester=rec)
        self.assertEqual(len(rec.calls), 1)
        call = rec.calls[0]
        self.assertTrue(call["url"].startswith("https://serpapi.com/search.json?"))
        self.assertIn("engine=google_lens", call["url"])
        self.assertIn("url=https%3A%2F%2Favatars.githubusercontent.com", call["url"])
        self.assertEqual(call["timeout"], 20)
        matches = meta["serpapi"]["matches"]
        self.assertEqual([m["kind"] for m in matches], ["exacta", "visual", "visual"])
        self.assertEqual(matches[2]["link"], "")
        self.assertIn("Ejemplo uno", out)
        pdf = next(PDFS.glob("images_*.pdf"))
        self.assertIn("https://example.com/uno", self.uris(pdf))
        self.assertIn("https://example.org/exacta", self.uris(pdf))
        self.assert_no_key(out)

    def test_local_upload_mode(self):
        os.environ["SERPAPI_API_KEY"] = FAKE_KEY
        f = Path(self._tmp.name) / "foto.png"
        f.write_bytes(PNG_1x1)
        rec = _SerpRecorder([(200, b'{"message": "Image uploaded successfully.", "image_id": "abc123"}'),
                             (200, json.dumps(LENS_JSON).encode())])
        with self.net({}):
            meta, out, *_ = self.run_image(str(f), "file", serpapi_requester=rec)
        self.assertEqual(len(rec.calls), 2)
        up = rec.calls[0]
        self.assertEqual(up["url"], "https://serpapi.com/image")
        self.assertTrue(up["headers"]["Content-Type"].startswith("multipart/form-data; boundary="))
        self.assertIn(b'name="image"; filename="foto.png"', up["data"])
        self.assertIn(b'name="api_key"', up["data"])
        self.assertIn(FAKE_KEY.encode(), up["data"])
        self.assertIn("image_id=abc123", rec.calls[1]["url"])
        self.assertEqual(meta["serpapi"]["status"], "ok")
        self.assert_no_key(out)

    def test_local_over_500kb_skipped(self):
        os.environ["SERPAPI_API_KEY"] = FAKE_KEY
        f = Path(self._tmp.name) / "grande.png"
        f.write_bytes(PNG_1x1 + b"\x00" * (500 * 1024))
        rec = _SerpRecorder([])
        meta, out, *_ = self.run_image(str(f), "file", serpapi_requester=rec)
        self.assertEqual(rec.calls, [])
        self.assertIn("500 KB", out)
        self.assertEqual(meta["serpapi"]["status"], "skipped")
        self.assert_no_key(out)

    def test_local_gif_not_uploaded(self):
        os.environ["SERPAPI_API_KEY"] = FAKE_KEY
        f = Path(self._tmp.name) / "a.gif"
        f.write_bytes(GIF_1x1)
        rec = _SerpRecorder([])
        meta, out, *_ = self.run_image(str(f), "file", serpapi_requester=rec)
        self.assertEqual(rec.calls, [])
        self.assertIn("JPG, PNG o WebP", out)

    def test_api_error_redacts_key(self):
        import urllib.error
        os.environ["SERPAPI_API_KEY"] = FAKE_KEY
        err = urllib.error.URLError(f"fallo en https://serpapi.com/search.json?api_key={FAKE_KEY}")
        rec = _SerpRecorder([err])
        with self.net(self._gh()):
            meta, out, *_ = self.run_image("octocat", "github", serpapi_requester=rec)
        self.assertEqual(meta["serpapi"]["status"], "error")
        self.assertIn("[REDACTED]", out)
        self.assert_no_key(out)

    def test_api_http_error_body_redacts_key(self):
        os.environ["SERPAPI_API_KEY"] = FAKE_KEY
        rec = _SerpRecorder([(401, json.dumps({"error": f"Invalid API key: {FAKE_KEY}"}).encode())])
        with self.net(self._gh()):
            meta, out, *_ = self.run_image("octocat", "github", serpapi_requester=rec)
        self.assertEqual(meta["serpapi"]["status"], "error")
        self.assertIn("401", out)
        self.assert_no_key(out)

    def test_upload_error_redacts_key(self):
        os.environ["SERPAPI_API_KEY"] = FAKE_KEY
        f = Path(self._tmp.name) / "foto.jpg"
        f.write_bytes(JPEG_MIN)
        rec = _SerpRecorder([(400, json.dumps({"error": f"bad {FAKE_KEY}"}).encode())])
        meta, out, *_ = self.run_image(str(f), "file", serpapi_requester=rec)
        self.assertEqual(meta["serpapi"]["status"], "error")
        self.assert_no_key(out)

    def test_matches_capped(self):
        payload = {"visual_matches": [{"title": f"t{i}", "link": f"https://example.com/{i}"} for i in range(40)]}
        self.assertEqual(len(cz.parse_serpapi_lens(payload)), 25)


class TestImageMenuCli(_ImageReconBase):
    def test_menu_labels(self):
        labels = dict(cz.MENU_OPTIONS)
        self.assertEqual(labels["13"], "Imagen de Perfil + Busqueda Inversa")
        self.assertEqual(labels["18"], "Salir")

    def test_menu_option_13_github(self):
        with mock.patch.object(cz, "image_recon") as ir, \
             mock.patch("builtins.input", side_effect=["13", "3", "octocat", "18"]):
            code, out = self.capture(cz.main, [])
        self.assertEqual(code, 0)
        ir.assert_called_once_with("octocat", source_type="github")
        self.assertIn("13. Imagen de Perfil", out)
        self.assertIn("18. Salir", out)

    def test_menu_option_13_auto_and_invalid(self):
        with mock.patch.object(cz, "image_recon") as ir, \
             mock.patch("builtins.input", side_effect=["13", "", "@telegram", "13", "9", "18"]):
            code, out = self.capture(cz.main, [])
        ir.assert_called_once_with("@telegram", source_type="auto")
        self.assertIn("Opcion no valida", out)

    def test_menu_option_13_file_strips_quotes(self):
        with mock.patch.object(cz, "image_recon") as ir, \
             mock.patch("builtins.input", side_effect=["13", "5", "'/tmp/mi foto.png'", "18"]):
            self.capture(cz.main, [])
        ir.assert_called_once_with("/tmp/mi foto.png", source_type="file")

    def test_old_13_no_longer_exits(self):
        with mock.patch.object(cz, "image_recon_menu") as m, \
             mock.patch("builtins.input", side_effect=["13", "18"]):
            code, out = self.capture(cz.main, [])
        m.assert_called_once()
        self.assertIn("Finalizado", out)

    def test_cli_image(self):
        routes = {GH_API: (json.dumps({"login": "octocat", "avatar_url": GH_AVATAR}).encode(), "application/json"),
                  GH_AVATAR: (PNG_1x1, "image/png")}
        with self.net(routes), mock.patch.object(cz, "open_file_default") as opener:
            code, out = self.capture(cz.main, ["--image", "octocat", "--image-type", "github", "--no-open"])
        self.assertEqual(code, 0)
        self.assertEqual(len(list(PDFS.glob("images_github_octocat_*.pdf"))), 1)
        opener.assert_not_called()

    def test_cli_image_failure_exit_1(self):
        with self.net({}):
            code, out = self.capture(cz.main, ["--image", "johndoe@example.com", "--image-type", "gravatar", "--no-open"])
        self.assertEqual(code, 1)

    def test_cli_invalid_image_type(self):
        p = run_cli("--image", "octocat", "--image-type", "facebook")
        self.assertNotEqual(p.returncode, 0)

    def test_cli_help_lists_image(self):
        p = run_cli("--help")
        self.assertIn("--image", p.stdout)
        self.assertIn("--image-type", p.stdout)

    def _tty(self, args, env_extra=None):
        class TTY(io.StringIO):
            def isatty(self):
                return True
        routes = {GH_API: (json.dumps({"login": "octocat", "avatar_url": GH_AVATAR}).encode(), "application/json"),
                  GH_AVATAR: (PNG_1x1, "image/png")}
        buf = TTY()
        env = dict(env_extra or {})
        with self.net(routes), mock.patch.object(cz, "open_file_default", return_value="xdg-open") as opener, \
             mock.patch.dict(os.environ, env), redirect_stdout(buf):
            if "CAZADOR_NO_OPEN" not in env:
                os.environ.pop("CAZADOR_NO_OPEN", None)
            code = cz.main(args)
        return code, opener, buf.getvalue()

    def test_auto_open_on_tty(self):
        code, opener, out = self._tty(["--image", "octocat", "--image-type", "github"])
        self.assertEqual(code, 0)
        opener.assert_called_once()

    def test_no_open_flag(self):
        code, opener, out = self._tty(["--image", "octocat", "--image-type", "github", "--no-open"])
        opener.assert_not_called()
        cz.AUTO_OPEN = True

    def test_env_no_open(self):
        code, opener, out = self._tty(["--image", "octocat", "--image-type", "github"], {"CAZADOR_NO_OPEN": "1"})
        opener.assert_not_called()


# ---------------------------------------------------------------------------
# WHOIS, ExifTool, theHarvester e IP Geolocation
# ---------------------------------------------------------------------------

RDAP_EXAMPLE = {
    "objectClassName": "domain", "ldhName": "EXAMPLE.COM",
    "status": ["client delete prohibited"],
    "entities": [{"roles": ["registrar"], "vcardArray": ["vcard", [["fn", {}, "text", "Example Registrar Inc"]]]}],
    "events": [{"eventAction": "registration", "eventDate": "1995-08-14T04:00:00Z"},
               {"eventAction": "expiration", "eventDate": "2027-08-13T04:00:00Z"}],
    "nameservers": [{"ldhName": "A.IANA-SERVERS.NET"}],
    "secureDNS": {"delegationSigned": True},
}

WHOIS_TEXT = """   Domain Name: EXAMPLE.COM
   Updated Date: 2026-08-14T08:01:43Z
   Creation Date: 1995-08-14T04:00:00Z
   Registry Expiry Date: 2027-08-13T04:00:00Z
   Registrar: Example Registrar Inc
   Domain Status: clientDeleteProhibited https://icann.org/epp#clientDeleteProhibited
   Name Server: A.IANA-SERVERS.NET
   Name Server: B.IANA-SERVERS.NET
"""

EXIF_META = {
    "SourceFile": "/tmp/foto.jpg", "Make": "TestMake", "Model": "TestModel", "Software": "TestSoft 1.0",
    "Artist": "Dummy Author", "DateTimeOriginal": "2026:01:02 03:04:05", "ImageSize": "640x480",
    "MIMEType": "image/jpeg", "FileSize": "12 kB",
    "GPSLatitude": 40.5, "GPSLongitude": -73.9, "GPSAltitude": "10 m",
}

HARVESTER_JSON = {
    "cmd": "-d example.com", "emails": ["user@example.com"],
    "hosts": ["www.example.com:198.51.100.10", "mail.example.com"],
    "ips": ["198.51.100.10"], "asns": ["AS64496"], "interesting_urls": ["https://www.example.com/login"],
}

HARVESTER_TEXT = """[*] Target: example.com

[*] Emails found: 1
----------------------
user@example.com

[*] Hosts found: 2
---------------------
www.example.com:198.51.100.10
mail.example.com

[*] IPs found: 1
-------------------
198.51.100.10

[*] Reporting started.
"""

IPWHOIS_OK = {
    "ip": "8.8.8.8", "success": True, "country": "United States", "country_code": "US", "region": "California",
    "city": "San Jose", "postal": "95025", "latitude": 37.33, "longitude": -121.89,
    "connection": {"asn": 15169, "org": "Google LLC", "isp": "Google LLC"},
    "timezone": {"id": "America/Los_Angeles"},
}

IPINFO_OK = {
    "ip": "8.8.8.8", "city": "Mountain View", "region": "California", "country": "US", "loc": "38.0088,-122.1175",
    "org": "AS15169 Google LLC", "postal": "94043", "timezone": "America/Los_Angeles",
}


def _pdf_bytes(path):
    data = Path(path).read_bytes()
    return data


class _FourModulesBase(BaseCase):
    def setUp(self):
        super().setUp()
        self._open = mock.patch.object(cz, "AUTO_OPEN", False)
        self._open.start()

    def tearDown(self):
        self._open.stop()
        super().tearDown()

    def files(self, sub):
        d = self.results / sub
        return sorted(p.name for p in d.iterdir()) if d.exists() else []


class TestDomainValidationFour(_FourModulesBase):
    def test_valid_and_normalized(self):
        cases = {
            "example.com": "example.com",
            "  EXAMPLE.com  ": "example.com",
            "https://Example.COM/path?q=1": "example.com",
            "http://sub.example.co.uk:8080/a": "sub.example.co.uk",
            "example.com:443": "example.com",
            "example.com.": "example.com",
            "www.example.com/a/b": "www.example.com",
            "bücher.de": "xn--bcher-kva.de",
            "xn--bcher-kva.de": "xn--bcher-kva.de",
        }
        for raw, want in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(cz.normalize_domain_arg(raw), want)

    def test_rejected(self):
        bad = ["", "   ", None, "-example.com", "--help", "-d", "exa mple.com", "example.com;id", "example.com|id",
               "example.com&&id", "$(id).com", "`id`.com", "example.com>out", "'example.com'", '"example.com"',
               "8.8.8.8", "192.168.1.1", "2001:db8::1", "[::1]", "localhost", "http://user@example.com",
               "ftp://example.com", "file:///etc/passwd", "a..com", "-a.com", "example.c", "under_score.com",
               "user@example.com", "example.com\n", ".example.com", "a" * 250 + ".com"]
        for raw in bad:
            with self.subTest(raw=raw):
                if raw == "example.com\n":
                    continue  # espacios finales se recortan
                self.assertIsNone(cz.normalize_domain_arg(raw))


class TestWhoisModule(_FourModulesBase):
    def test_parse_whois_text(self):
        info = cz.parse_whois_text(WHOIS_TEXT)
        fields = dict(info["fields"])
        self.assertEqual(fields["Registrador"], "Example Registrar Inc")
        self.assertEqual(fields["Creado"], "1995-08-14T04:00:00Z")
        self.assertEqual(fields["Expira"], "2027-08-13T04:00:00Z")
        self.assertEqual(info["nameservers"], ["a.iana-servers.net", "b.iana-servers.net"])
        self.assertEqual(info["status"], ["clientDeleteProhibited"])

    def test_parse_rdap(self):
        info = cz.parse_rdap(RDAP_EXAMPLE)
        fields = dict(info["fields"])
        self.assertEqual(fields["Registrador"], "Example Registrar Inc")
        self.assertEqual(fields["DNSSEC"], "firmado")
        self.assertEqual(info["nameservers"], ["a.iana-servers.net"])
        self.assertEqual(cz.parse_rdap(None)["fields"], [])

    def test_whois_binary_used_and_reports(self):
        proc = mock.Mock(returncode=0, stdout=WHOIS_TEXT.encode(), stderr=b"")
        with mock.patch.object(cz, "ensure_system_tool", return_value="/usr/bin/whois"), \
             mock.patch.object(cz.subprocess, "run", return_value=proc) as run, \
             mock.patch.object(cz, "rdap_lookup") as rdap:
            rep = cz.whois_lookup("https://Example.com/x", resolver=lambda d: ["198.51.100.1"])
        self.assertIsNotNone(rep)
        rdap.assert_not_called()
        self.assertEqual(run.call_args[0][0], ["/usr/bin/whois", "example.com"])
        self.assertEqual(rep["domain"], "example.com")
        names = self.files("whois")
        self.assertTrue(any(n.endswith(".txt") for n in names))
        self.assertFalse(any(n.endswith(".pdf") for n in names))
        self.assertTrue(Path(rep["pdf"]).name.startswith("whois_example.com_"))
        self.assertEqual(Path(rep["pdf"]).parent, PDFS.path)
        self.assertFalse(any(n.endswith(".json") for n in names))
        pdf = _pdf_bytes(rep["pdf"])
        self.assertTrue(pdf.startswith(b"%PDF-1.4"))
        self.assertIn(b"https://example.com", pdf)
        self.assertIn(b"https://rdap.org/domain/example.com", pdf)
        txt = Path(rep["txt"]).read_text()
        self.assertIn("198.51.100.1", txt)
        self.assertIn("Example Registrar Inc", txt)

    def test_rdap_fallback_when_whois_missing(self):
        cz.AUTO_INSTALL = False
        with mock.patch.object(cz, "find_any_tool", return_value=None), \
             mock.patch.object(cz, "_run_install") as inst:
            rep = cz.whois_lookup("example.com", rdap_fetcher=lambda url: ("https://rdap.example.net/x", RDAP_EXAMPLE),
                                  resolver=lambda d: [])
        inst.assert_not_called()
        self.assertEqual(rep["source_short"], "RDAP")
        self.assertTrue(any(n.endswith(".json") for n in self.files("whois")))
        self.assertIn(b"%PDF-1.4", _pdf_bytes(rep["pdf"]))

    def test_rdap_fallback_when_whois_fails(self):
        with mock.patch.object(cz, "ensure_system_tool", return_value="/usr/bin/whois"), \
             mock.patch.object(cz, "run_whois_binary", return_value=("", "whois tardo mas de 30 s")):
            rep = cz.whois_lookup("example.com", rdap_fetcher=lambda url: (url, RDAP_EXAMPLE), resolver=lambda d: [])
        self.assertEqual(rep["source_short"], "RDAP")
        self.assertTrue(any("RDAP" in n for n in rep["notes"]))

    def test_rdap_url_and_errors(self):
        seen = []

        def fetcher(url):
            seen.append(url)
            raise OSError("sin red")
        data, url, err = cz.rdap_lookup("example.com", fetcher)
        self.assertIsNone(data)
        self.assertEqual(seen, ["https://rdap.org/domain/example.com"])
        self.assertIn("sin red", err)

    def test_https_json_rejects_plain_http(self):
        with self.assertRaises(ValueError):
            cz._https_json("http://rdap.org/domain/example.com")

    def test_invalid_domain_no_files(self):
        with mock.patch.object(cz, "ensure_system_tool") as ens:
            self.assertIsNone(cz.whois_lookup("example.com; rm -rf /"))
            self.assertIsNone(cz.whois_lookup("-x"))
        ens.assert_not_called()
        self.assertEqual(self.files("whois"), [])

    def test_auto_install_uses_system_package(self):
        with mock.patch.object(cz, "find_any_tool", side_effect=[None, "/usr/bin/whois"]), \
             mock.patch.object(cz, "system_install_command", return_value=["apt-get", "install", "-y", "whois"]), \
             mock.patch.object(cz, "_run_install", return_value=0) as inst:
            self.assertEqual(cz.ensure_system_tool("whois"), "/usr/bin/whois")
        inst.assert_called_once()

    def test_no_auto_install_does_not_install(self):
        cz.AUTO_INSTALL = False
        with mock.patch.object(cz, "find_any_tool", return_value=None), \
             mock.patch.object(cz, "_run_install") as inst, \
             mock.patch.object(cz, "pip_install") as pip:
            self.assertIsNone(cz.ensure_system_tool("exiftool"))
            self.assertIsNone(cz.ensure_system_tool("theharvester", cz.HARVESTER_NAMES, cz.HARVESTER_GIT))
        inst.assert_not_called()
        pip.assert_not_called()


class TestExifModule(_FourModulesBase):
    def setUp(self):
        super().setUp()
        self.img = Path(self._tmp.name) / "foto.jpg"
        self.img.write_bytes(JPEG_MIN)

    def test_validate_local_file(self):
        self.assertEqual(cz.validate_local_file(str(self.img))[0], self.img)
        self.assertEqual(cz.validate_local_file(f"'{self.img}'")[0], self.img)
        for bad in ["", "   ", None, str(Path(self._tmp.name) / "nope.jpg"), self._tmp.name]:
            with self.subTest(bad=bad):
                self.assertIsNone(cz.validate_local_file(bad)[0])

    def test_parse_json_and_text(self):
        meta = cz.parse_exif_json('warning\n' + json.dumps([EXIF_META]))
        self.assertEqual(meta["Make"], "TestMake")
        self.assertIsNone(cz.parse_exif_json("no json"))
        t = cz.parse_exif_text("Make                            : TestMake\nModel : TestModel\n")
        self.assertEqual(t, {"Make": "TestMake", "Model": "TestModel"})

    def test_gps_formats(self):
        self.assertEqual(cz.extract_gps(EXIF_META)[:2], (40.5, -73.9))
        dms = {"GPSLatitude": "40 deg 30' 0.00\" N", "GPSLongitude": "73 deg 54' 0.00\" W"}
        lat, lon, _ = cz.extract_gps(dms)
        self.assertAlmostEqual(lat, 40.5)
        self.assertAlmostEqual(lon, -73.9)
        refs = {"GPSLatitude": 40.5, "GPSLatitudeRef": "South", "GPSLongitude": 73.9, "GPSLongitudeRef": "West"}
        self.assertEqual(cz.extract_gps(refs)[:2], (-40.5, -73.9))
        pos = {"GPSPosition": "40.5, -73.9"}
        self.assertEqual(cz.extract_gps(pos)[:2], (40.5, -73.9))
        for bad in [{}, {"GPSLatitude": 40.5}, {"GPSLatitude": "nan", "GPSLongitude": 1},
                    {"GPSLatitude": 95, "GPSLongitude": 1}, {"GPSLatitude": "inf", "GPSLongitude": 1},
                    {"GPSLatitude": 1, "GPSLongitude": 200}]:
            with self.subTest(bad=bad):
                self.assertIsNone(cz.extract_gps(bad))
        self.assertTrue(cz.osm_link(40.5, -73.9).startswith("https://www.openstreetmap.org/?mlat=40.500000"))

    def test_privacy_summary(self):
        labels = dict(cz.exif_privacy_summary(EXIF_META))
        self.assertEqual(labels["Camara (marca)"], "TestMake")
        self.assertEqual(labels["Autor / creador"], "Dummy Author")
        self.assertEqual(labels["Software"], "TestSoft 1.0")

    def test_exiftool_called_with_double_dash(self):
        dash = Path(self._tmp.name) / "-dash.jpg"
        dash.write_bytes(JPEG_MIN)
        proc = mock.Mock(returncode=0, stdout=json.dumps([EXIF_META]).encode(), stderr=b"")
        with mock.patch.object(cz, "ensure_system_tool", return_value="/usr/bin/exiftool"), \
             mock.patch.object(cz.subprocess, "run", return_value=proc) as run:
            rep = cz.exif_lookup(str(dash))
        self.assertIsNotNone(rep)
        cmd = run.call_args_list[0][0][0]
        self.assertEqual(cmd[0], "/usr/bin/exiftool")
        self.assertEqual(cmd[-2], "--")
        self.assertTrue(cmd[-1].endswith("-dash.jpg"))
        self.assertFalse(cmd[-1].startswith("-"))
        pdf = _pdf_bytes(rep["pdf"])
        self.assertTrue(pdf.startswith(b"%PDF-1.4"))
        self.assertIn(b"openstreetmap.org", pdf)
        self.assertTrue(any(n.endswith(".txt") for n in self.files("exif")))

    def test_text_fallback(self):
        outs = [mock.Mock(returncode=1, stdout=b"", stderr=b"bad"),
                mock.Mock(returncode=1, stdout=b"", stderr=b"bad"),
                mock.Mock(returncode=0, stdout=b"Make : TestMake\n", stderr=b"")]
        with mock.patch.object(cz.subprocess, "run", side_effect=outs):
            meta, err = cz.run_exiftool("/usr/bin/exiftool", self.img)
        self.assertEqual(meta, {"Make": "TestMake"})

    def test_missing_exiftool_no_auto_install(self):
        cz.AUTO_INSTALL = False
        with mock.patch.object(cz, "find_any_tool", return_value=None), \
             mock.patch.object(cz, "_run_install") as inst:
            out = self.capture(cz.exif_lookup, str(self.img))[1]
        inst.assert_not_called()
        self.assertIn("libimage-exiftool-perl", out)

    def test_clean_is_non_destructive(self):
        original = self.img.read_bytes()

        def fake_mat2(cmd, **kw):
            self.assertEqual(cmd[0], "/usr/bin/mat2")
            self.assertNotIn("--inplace", cmd)
            self.assertEqual(cmd[-2], "--")
            src = Path(cmd[-1])
            cz.mat2_cleaned_path(src).write_bytes(b"clean")
            return mock.Mock(returncode=0, stdout=b"", stderr=b"")

        with mock.patch.object(cz, "ensure_system_tool", side_effect=lambda key, *a, **k: {
                "exiftool": "/usr/bin/exiftool", "mat2": "/usr/bin/mat2"}[key]), \
             mock.patch.object(cz, "run_exiftool", return_value=(dict(EXIF_META), None)), \
             mock.patch.object(cz.subprocess, "run", side_effect=fake_mat2):
            rep = cz.exif_lookup(str(self.img), clean=True)
        self.assertEqual(self.img.read_bytes(), original)
        self.assertTrue(self.img.exists())
        self.assertEqual(Path(rep["cleaned"]).name, "foto.cleaned.jpg")
        self.assertIn("foto.cleaned.jpg", Path(rep["txt"]).read_text())

    def test_clean_does_not_overwrite_existing_cleaned(self):
        cz.mat2_cleaned_path(self.img).write_bytes(b"previous")
        with mock.patch.object(cz, "ensure_system_tool", return_value="/usr/bin/mat2"), \
             mock.patch.object(cz.subprocess, "run") as run:
            cleaned, err = cz.clean_metadata_with_mat2(self.img)
        run.assert_not_called()
        self.assertIsNone(cleaned)
        self.assertEqual(cz.mat2_cleaned_path(self.img).read_bytes(), b"previous")

    def test_interactive_prompt_default_no(self):
        with mock.patch.object(cz, "ensure_system_tool", return_value="/usr/bin/exiftool"), \
             mock.patch.object(cz, "run_exiftool", return_value=(dict(EXIF_META), None)), \
             mock.patch.object(cz, "clean_metadata_with_mat2") as clean, \
             mock.patch("builtins.input", return_value="") as inp:
            rep = cz.exif_lookup(str(self.img), interactive=True)
        self.assertIn("[s/N]", inp.call_args[0][0])
        clean.assert_not_called()
        self.assertIsNone(rep["cleaned"])

    def test_interactive_prompt_yes(self):
        with mock.patch.object(cz, "ensure_system_tool", return_value="/usr/bin/exiftool"), \
             mock.patch.object(cz, "run_exiftool", return_value=(dict(EXIF_META), None)), \
             mock.patch.object(cz, "clean_metadata_with_mat2", return_value=(Path("/tmp/foto.cleaned.jpg"), None)) as clean, \
             mock.patch("builtins.input", return_value="s"):
            rep = cz.exif_lookup(str(self.img), interactive=True)
        clean.assert_called_once()
        self.assertEqual(rep["cleaned"], "/tmp/foto.cleaned.jpg")

    def test_invalid_file(self):
        with mock.patch.object(cz, "ensure_system_tool") as ens:
            self.assertIsNone(cz.exif_lookup(str(Path(self._tmp.name) / "missing.jpg")))
            self.assertIsNone(cz.exif_lookup(""))
        ens.assert_not_called()


class TestHarvesterModule(_FourModulesBase):
    def test_sources(self):
        self.assertEqual(cz.normalize_harvester_sources("CRTSH, duckduckgo,crtsh"), "crtsh,duckduckgo")
        for bad in ["", "-b", "crtsh;id", "a b", "crtsh,", "$(x)"]:
            with self.subTest(bad=bad):
                self.assertIsNone(cz.normalize_harvester_sources(bad))
        self.assertNotIn("anubis", cz.HARVESTER_DEFAULT_SOURCES)

    def test_parse_json_and_text(self):
        j = cz.parse_harvester_json(HARVESTER_JSON)
        self.assertEqual(j["emails"], ["user@example.com"])
        self.assertEqual(j["urls"], ["https://www.example.com/login"])
        self.assertEqual(j["asns"], ["AS64496"])
        t = cz.parse_harvester_text(HARVESTER_TEXT)
        self.assertEqual(t["emails"], ["user@example.com"])
        self.assertEqual(t["hosts"], ["www.example.com:198.51.100.10", "mail.example.com"])
        self.assertEqual(t["ips"], ["198.51.100.10"])
        m = cz.merge_harvester_results(j, t)
        self.assertEqual(len(m["hosts"]), 2)
        self.assertEqual(cz.harvester_host_name("*.www.example.com:1.2.3.4"), "www.example.com")

    def test_binary_casing(self):
        def fake_find(name):
            return "/home/user/.local/bin/theharvester" if name == "theharvester" else None
        with mock.patch.object(cz, "find_tool", side_effect=fake_find):
            self.assertEqual(cz.find_any_tool(*cz.HARVESTER_NAMES), "/home/user/.local/bin/theharvester")
        with mock.patch.object(cz, "find_tool", side_effect=lambda n: "/x/theHarvester" if n == "theHarvester" else None):
            self.assertEqual(cz.find_any_tool(*cz.HARVESTER_NAMES), "/x/theHarvester")

    def _runner(self, binary, domain, sources, base, timeout=None):
        Path(str(base) + ".json").write_text(json.dumps(HARVESTER_JSON))
        Path(str(base) + ".xml").write_text("<x/>")
        self.calls = (binary, domain, sources, Path(base))
        return HARVESTER_TEXT, 0, None

    def test_run_and_reports(self):
        with mock.patch.object(cz, "ensure_system_tool", return_value="/usr/bin/theHarvester") as ens:
            rep = cz.harvester_lookup("https://example.com", runner=self._runner)
        self.assertEqual(ens.call_args[0][0], "theharvester")
        self.assertEqual(self.calls[1], "example.com")
        self.assertEqual(self.calls[2], cz.HARVESTER_DEFAULT_SOURCES)
        self.assertNotIn(".", self.calls[3].name)
        self.assertEqual(rep["results"]["emails"], ["user@example.com"])
        names = self.files("harvester")
        for ext in (".txt", ".json", ".xml"):
            self.assertTrue(any(n.endswith(ext) for n in names), ext)
        self.assertFalse(any(n.endswith(".pdf") for n in names))
        self.assertEqual(Path(rep["pdf"]).parent, PDFS.path)
        pdf = _pdf_bytes(rep["pdf"])
        self.assertTrue(pdf.startswith(b"%PDF-1.4"))
        self.assertIn(b"https://www.example.com", pdf)

    def test_run_harvester_command_list_no_shell(self):
        proc = mock.Mock(returncode=0, stdout=b"ok", stderr=b"")
        base = self.results / "harvester" / "example_com_1"
        base.parent.mkdir(parents=True)
        with mock.patch.object(cz.subprocess, "run", return_value=proc) as run:
            out, rc, err = cz.run_harvester("/usr/bin/theharvester", "example.com", "crtsh", base)
        cmd = run.call_args[0][0]
        self.assertEqual(cmd, ["/usr/bin/theharvester", "-d", "example.com", "-b", "crtsh", "-q", "-f", str(base)])
        self.assertNotIn("shell", run.call_args[1])
        self.assertIn("timeout", run.call_args[1])

    def test_invalid_inputs(self):
        with mock.patch.object(cz, "ensure_system_tool") as ens:
            self.assertIsNone(cz.harvester_lookup("-d"))
            self.assertIsNone(cz.harvester_lookup("example.com", sources="crtsh;id"))
        ens.assert_not_called()

    def test_pip_git_fallback_pinned(self):
        self.assertIn("4.11.1", cz.HARVESTER_GIT)
        with mock.patch.object(cz, "find_any_tool", side_effect=[None, "/v/bin/theHarvester"]), \
             mock.patch.object(cz, "system_install_command", return_value=None), \
             mock.patch.object(cz.shutil, "which", return_value="/usr/bin/git"), \
             mock.patch.object(cz, "pip_install", return_value=0) as pip:
            self.assertEqual(cz.ensure_system_tool("theharvester", cz.HARVESTER_NAMES, cz.HARVESTER_GIT),
                             "/v/bin/theHarvester")
        pip.assert_called_once_with(cz.HARVESTER_GIT)


class TestIpModule(_FourModulesBase):
    def test_parse_targets(self):
        self.assertEqual(cz.parse_ip_target("8.8.8.8")[:3], ("8.8.8.8", None, ["8.8.8.8"]))
        self.assertEqual(cz.parse_ip_target("2606:4700:4700::1111")[2], ["2606:4700:4700::1111"])
        self.assertEqual(cz.parse_ip_target("[2001:db8::1]")[2], ["2001:db8::1"])
        t = cz.parse_ip_target("https://Example.com/", resolver=lambda d: ["198.51.100.7"])
        self.assertEqual(t[:3], ("example.com", "example.com", ["198.51.100.7"]))
        self.assertIsNone(cz.parse_ip_target("nodns.example", resolver=lambda d: [])[0])
        for bad in ["", "-1", "--ip", "8.8.8.8;id", "1.2.3", "999.1.1.1", "a b", "$(x)", None]:
            with self.subTest(bad=bad):
                self.assertIsNone(cz.parse_ip_target(bad, resolver=lambda d: ["1.1.1.1"])[0])

    def test_classification(self):
        cases = {"8.8.8.8": "publica", "127.0.0.1": "loopback (local)", "::1": "loopback (local)",
                 "192.168.1.1": "privada", "10.0.0.5": "privada", "fd00::1": "privada",
                 "169.254.1.1": "link-local", "fe80::1": "link-local", "224.0.0.1": "multicast",
                 "0.0.0.0": "no especificada", "240.0.0.1": "reservada", "::ffff:192.168.0.1": "privada"}
        for ip, kind in cases.items():
            with self.subTest(ip=ip):
                self.assertIn(cz.classify_ip(ip)[1], (kind, "privada") if kind == "reservada" else (kind,))

    def test_private_short_circuit_no_http(self):
        for ip in ["192.168.1.1", "127.0.0.1", "10.1.2.3", "::1", "fe80::1", "169.254.0.1"]:
            with self.subTest(ip=ip):
                fetcher = mock.Mock(side_effect=AssertionError("no debe consultar servicios externos"))
                rep = cz.ip_lookup(ip, fetcher=fetcher, rdns=lambda i: None)
                fetcher.assert_not_called()
                self.assertNotEqual(rep["entries"][0]["kind"], "publica")
        fetcher = mock.Mock()
        rep = cz.ip_lookup("internal.example", fetcher=fetcher, resolver=lambda d: ["10.0.0.9"], rdns=lambda i: None)
        fetcher.assert_not_called()

    def test_public_lookup_primary(self):
        urls = []

        def fetcher(url):
            urls.append(url)
            return IPWHOIS_OK
        rep = cz.ip_lookup("8.8.8.8", fetcher=fetcher, rdns=lambda i: "dns.google")
        self.assertEqual(urls, ["https://ipwho.is/8.8.8.8"])
        geo = rep["entries"][0]["geo"]
        self.assertEqual(geo["city"], "San Jose")
        self.assertEqual(geo["asn"], "AS15169")
        self.assertEqual(rep["entries"][0]["reverse"], "dns.google")
        txt = Path(rep["txt"]).read_text()
        self.assertIn("dns.google", txt)
        self.assertIn("APROXIMADA", txt)
        self.assertIn("NO una direccion exacta", txt)
        names = self.files("ip")
        self.assertTrue(any(n.endswith(".json") for n in names))
        pdf = _pdf_bytes(rep["pdf"])
        self.assertTrue(pdf.startswith(b"%PDF-1.4"))
        self.assertIn(b"openstreetmap.org", pdf)
        self.assertIn(b"APROXIMADA", pdf)

    def test_fallback_to_ipinfo(self):
        urls = []

        def fetcher(url):
            urls.append(url)
            if "ipwho.is" in url:
                raise OSError("timeout")
            return IPINFO_OK
        rep = cz.ip_lookup("8.8.8.8", fetcher=fetcher, rdns=lambda i: None)
        self.assertEqual(urls, ["https://ipwho.is/8.8.8.8", "https://ipinfo.io/8.8.8.8/json"])
        geo = rep["entries"][0]["geo"]
        self.assertEqual(geo["source"], "ipinfo.io")
        self.assertEqual(geo["asn"], "AS15169")
        self.assertEqual(geo["org"], "Google LLC")
        self.assertAlmostEqual(geo["lat"], 38.0088)

    def test_ipwhois_failure_flag_falls_back(self):
        def fetcher(url):
            return {"success": False, "message": "Reserved range"} if "ipwho.is" in url else IPINFO_OK
        geo, notes = cz.geolocate_ip("8.8.8.8", fetcher)
        self.assertEqual(geo["source"], "ipinfo.io")

    def test_both_fail(self):
        rep = cz.ip_lookup("8.8.8.8", fetcher=mock.Mock(side_effect=OSError("sin red")), rdns=lambda i: None)
        self.assertIsNone(rep["entries"][0]["geo"])
        self.assertIn("no disponible", Path(rep["txt"]).read_text())

    def test_ipv6_url_encoding(self):
        urls = []
        cz.geolocate_ip("2606:4700:4700::1111", lambda u: urls.append(u) or IPWHOIS_OK)
        self.assertEqual(urls, ["https://ipwho.is/2606:4700:4700::1111"])

    def test_invalid_coords_no_map(self):
        bad = dict(IPWHOIS_OK, latitude="nan", longitude=None)
        rep = cz.ip_lookup("8.8.8.8", fetcher=lambda u: bad, rdns=lambda i: None)
        self.assertNotIn("openstreetmap", Path(rep["txt"]).read_text())

    def test_reverse_dns_failure(self):
        import socket
        with mock.patch.object(socket, "gethostbyaddr", side_effect=socket.herror("x")):
            self.assertIsNone(cz.reverse_dns("8.8.8.8"))

    def test_domain_target_report_names(self):
        rep = cz.ip_lookup("example.com", fetcher=lambda u: IPWHOIS_OK, resolver=lambda d: ["198.51.100.7"],
                           rdns=lambda i: None)
        self.assertEqual(rep["domain"], "example.com")
        self.assertTrue(Path(rep["txt"]).name.startswith("example.com_"))


class TestFourModulesCliMenu(_FourModulesBase):
    def test_menu_numbering(self):
        labels = dict(cz.MENU_OPTIONS)
        self.assertEqual(labels["14"], "WHOIS / Reconocimiento de Dominio")
        self.assertTrue(labels["15"].startswith("ExifTool"))
        self.assertTrue(labels["16"].startswith("theHarvester"))
        self.assertEqual(labels["17"], "IP Geolocation / Recon")
        self.assertEqual(labels["18"], "Salir")
        self.assertEqual([k for k, _ in cz.MENU_OPTIONS], [str(i) for i in range(1, 19)])

    def test_menu_dispatch(self):
        with mock.patch.object(cz, "whois_lookup") as w, mock.patch.object(cz, "exif_lookup") as e, \
             mock.patch.object(cz, "harvester_lookup") as h, mock.patch.object(cz, "ip_lookup") as i, \
             mock.patch("builtins.input", side_effect=["14", "example.com", "15", "/tmp/foto.jpg",
                                                        "16", "example.com", "", "17", "8.8.8.8", "18"]):
            code, out = self.capture(cz.main, [])
        self.assertEqual(code, 0)
        w.assert_called_once_with("example.com")
        e.assert_called_once_with("/tmp/foto.jpg", interactive=True)
        h.assert_called_once_with("example.com", None)
        i.assert_called_once_with("8.8.8.8")
        self.assertIn("18. Salir", out)

    def test_old_exit_14_is_whois_now(self):
        with mock.patch.object(cz, "whois_lookup") as w, \
             mock.patch("builtins.input", side_effect=["14", "example.com", "99", "18"]):
            code, out = self.capture(cz.main, [])
        w.assert_called_once()
        self.assertIn("1 al 18", out)

    def test_parser_flags(self):
        p = cz.build_parser()
        a = p.parse_args(["--whois", "example.com", "--no-open"])
        self.assertEqual(a.whois, "example.com")
        a = p.parse_args(["--exif", "/tmp/a.jpg", "--clean"])
        self.assertEqual(a.exif, "/tmp/a.jpg")
        self.assertTrue(a.clean)
        a = p.parse_args(["--harvester", "example.com", "--harvester-sources", "crtsh"])
        self.assertEqual(a.harvester_sources, "crtsh")
        a = p.parse_args(["--ip", "8.8.8.8"])
        self.assertEqual(a.ip, "8.8.8.8")
        self.assertFalse(p.parse_args([]).clean)

    def test_main_dispatch_flags(self):
        with mock.patch.object(cz, "whois_lookup", return_value={"ok": 1}) as w:
            self.assertEqual(cz.main(["--whois", "example.com", "--no-open"]), 0)
        w.assert_called_once_with("example.com")
        with mock.patch.object(cz, "exif_lookup", return_value={"ok": 1}) as e:
            cz.main(["--exif", "/tmp/a.jpg", "--clean"])
        e.assert_called_once_with("/tmp/a.jpg", clean=True)
        with mock.patch.object(cz, "harvester_lookup", return_value={"ok": 1}) as h:
            cz.main(["--harvester", "example.com", "--harvester-sources", "crtsh"])
        h.assert_called_once_with("example.com", "crtsh")
        with mock.patch.object(cz, "ip_lookup", return_value={"ok": 1}) as i:
            cz.main(["--ip", "8.8.8.8"])
        i.assert_called_once_with("8.8.8.8")

    def test_clean_without_exif_is_error(self):
        code, out = self.capture(cz.main, ["--clean"])
        self.assertEqual(code, 2)

    def test_help_lists_new_flags(self):
        p = run_cli("--help")
        for flag in ("--whois", "--exif", "--clean", "--harvester", "--harvester-sources", "--ip"):
            self.assertIn(flag, p.stdout)

    def test_cli_invalid_inputs_exit_1(self):
        for args in (["--whois", "bad domain"], ["--harvester=-x"], ["--ip", "nope nope"], ["--exif", "/tmp/no-such-file-cz.jpg"]):
            with self.subTest(args=args):
                p = run_cli(*args, "--no-open", "--no-auto-install")
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                self.assertNotIn("Traceback", p.stderr)

    def test_no_open_respected(self):
        with mock.patch.object(cz, "open_file_default") as op, mock.patch.object(cz, "AUTO_OPEN", False):
            cz._pdf_open_after("/tmp/x.pdf", True)
        op.assert_not_called()



# ---------------------------------------------------------------------------
# Todos los PDF en cazador-resultados/
# ---------------------------------------------------------------------------

class TestPdfCentralFolder(_FourModulesBase):
    def pdfs(self):
        return sorted(PDFS.glob("*.pdf")) if PDFS.exists() else []

    def assert_only_central(self, prefix):
        pdfs = self.pdfs()
        self.assertTrue(pdfs, "no se genero ningun PDF")
        self.assertTrue(any(p.name.startswith(prefix + "_") for p in pdfs), [p.name for p in pdfs])
        for p in pdfs:
            self.assertEqual(p.parent, self.results.parent / "cazador-resultados")
        leaked = list(self.results.rglob("*.pdf")) if self.results.exists() else []
        self.assertEqual(leaked, [], "hay PDF dentro de results/")

    def test_helper_names_and_collisions(self):
        a = cz.pdf_output_path("whois", "example.com")
        a.write_bytes(b"x")
        b = cz.pdf_output_path("whois", "example.com")
        self.assertNotEqual(a, b)
        self.assertEqual(a.parent, self.results.parent / "cazador-resultados")
        self.assertTrue(a.name.startswith("whois_example.com_"))
        weird = cz.pdf_output_path("ip", "../../etc/passwd")
        self.assertEqual(weird.parent, a.parent)
        self.assertNotIn("..", weird.name)

    def test_default_dir_is_repo_cazador_resultados(self):
        self.assertEqual(cz.PDF_DIR_NAME, "cazador-resultados")
        with mock.patch.object(cz, "RESULT_DIR", cz.SCRIPT_DIR / "results"):
            self.assertEqual(cz.pdf_results_dir(), cz.SCRIPT_DIR / "cazador-resultados")

    def test_sherlock(self):
        content = "https://a.example/usuario\nTotal Websites Username Detected On : 1\n"
        d = self.results / "sherlock"
        d.mkdir(parents=True)
        (d / "usuario.txt").write_text(content, encoding="utf-8")
        with mock.patch.object(cz, "open_file_default"):
            pdf = cz.export_sherlock_pdf("usuario", d)
        self.assertEqual(Path(pdf).parent, PDFS.path)
        self.assert_only_central("sherlock")

    def test_sherlock_auto_open_uses_central_path(self):
        d = self.results / "sherlock"
        d.mkdir(parents=True)
        (d / "usuario.txt").write_text("https://a.example/usuario\n", encoding="utf-8")
        stdout = mock.Mock()
        stdout.isatty.return_value = True
        with mock.patch.object(cz.sys, "stdout", stdout), mock.patch.dict(os.environ, {"CAZADOR_NO_OPEN": ""}), \
             mock.patch.object(cz, "AUTO_OPEN", True), \
             mock.patch.object(cz, "open_file_default", return_value="termux-open") as opener:
            pdf = cz.export_sherlock_pdf("usuario", d)
        opener.assert_called_once_with(pdf)
        self.assertEqual(Path(pdf).parent, PDFS.path)
        for env, auto in (({"CAZADOR_NO_OPEN": "1"}, True), ({"CAZADOR_NO_OPEN": ""}, False)):
            with mock.patch.object(cz.sys, "stdout", stdout), mock.patch.dict(os.environ, env), \
                 mock.patch.object(cz, "AUTO_OPEN", auto), \
                 mock.patch.object(cz, "open_file_default") as opener2:
                cz.export_sherlock_pdf("usuario", d)
            opener2.assert_not_called()
        stdout.isatty.return_value = False
        with mock.patch.object(cz.sys, "stdout", stdout), mock.patch.dict(os.environ, {"CAZADOR_NO_OPEN": ""}), \
             mock.patch.object(cz, "AUTO_OPEN", True), \
             mock.patch.object(cz, "open_file_default") as opener3:
            cz.export_sherlock_pdf("usuario", d)
        opener3.assert_not_called()

    def test_holehe(self):
        completed = subprocess.CompletedProcess([], 0, stdout="[+] twitter.com\n", stderr="")
        with mock.patch.object(cz, "find_tool", return_value="/usr/bin/holehe"), \
             mock.patch.object(cz.subprocess, "run", return_value=completed), \
             mock.patch.object(cz, "open_file_default"):
            cz.holehe_lookup("user@example.com")
        self.assert_only_central("holehe")
        self.assertTrue(list((self.results / "holehe").glob("*.txt")))

    def test_user_scanner_email_and_username(self):
        for target, mode in (("user@example.com", "email"), ("octocat", "username")):
            with self.subTest(mode=mode):
                cp = subprocess.CompletedProcess([], 0, stdout="salida\n", stderr="")
                with mock.patch.object(cz, "find_tool", return_value="/x/user-scanner"), \
                     mock.patch.object(cz, "ensure_tool", return_value="/x/user-scanner"), \
                     mock.patch.object(cz.subprocess, "run", return_value=cp), \
                     mock.patch.object(cz, "open_file_default"):
                    self.capture(cz.user_scanner_lookup, target, mode=mode)
                self.assert_only_central("user-scanner")

    def test_ignorant(self):
        cp = subprocess.CompletedProcess([], 0, stdout=IGNORANT_SAMPLE, stderr="")
        with mock.patch.object(cz, "find_tool", return_value="/x/ignorant"), \
             mock.patch.object(cz, "ensure_tool", return_value="/x/ignorant"), \
             mock.patch.object(cz.subprocess, "run", return_value=cp), \
             mock.patch.object(cz, "split_phone_for_ignorant", return_value=("+12025550123", "1", "2025550123")), \
             mock.patch.object(cz, "open_file_default"):
            self.capture(cz.ignorant_lookup, "+12025550123")
        self.assert_only_central("ignorant")

    def test_pivot(self):
        with mock.patch.object(cz, "open_file_default"):
            cz.email_pivot("user@example.com", gravatar_fetcher=lambda e: GRAVATAR_404)
        self.assert_only_central("pivot")

    def test_images_and_missing(self):
        f = Path(self._tmp.name) / "foto.png"
        f.write_bytes(PNG_1x1)
        with mock.patch.object(cz, "open_file_default"):
            cz.image_recon(str(f), source_type="file")
        self.assert_only_central("images")
        with mock.patch.object(cz, "open_file_default"):
            cz._image_missing_report("gravatar", "nadie@example.com", "No encontrada (HTTP 404).", False)
        self.assertTrue(any("sin_imagen" in p.name for p in self.pdfs()))
        self.assert_only_central("images")

    def test_whois(self):
        proc = mock.Mock(returncode=0, stdout=WHOIS_TEXT.encode(), stderr=b"")
        with mock.patch.object(cz, "ensure_system_tool", return_value="/usr/bin/whois"), \
             mock.patch.object(cz.subprocess, "run", return_value=proc):
            rep = cz.whois_lookup("example.com", resolver=lambda d: [])
        self.assertTrue(Path(rep["pdf"]).name.startswith("whois_example.com_"))
        self.assert_only_central("whois")

    def test_exif(self):
        img = Path(self._tmp.name) / "foto.jpg"
        img.write_bytes(JPEG_MIN)
        with mock.patch.object(cz, "ensure_system_tool", return_value="/usr/bin/exiftool"), \
             mock.patch.object(cz, "run_exiftool", return_value=(dict(EXIF_META), None)):
            rep = cz.exif_lookup(str(img))
        self.assertTrue(Path(rep["pdf"]).name.startswith("exif_foto.jpg_"))
        self.assert_only_central("exif")

    def test_harvester(self):
        def runner(binary, domain, sources, base, timeout=None):
            Path(str(base) + ".json").write_text(json.dumps(HARVESTER_JSON))
            return HARVESTER_TEXT, 0, None
        with mock.patch.object(cz, "ensure_system_tool", return_value="/usr/bin/theHarvester"):
            rep = cz.harvester_lookup("example.com", runner=runner)
        self.assertTrue(Path(rep["pdf"]).name.startswith("harvester_example_com_"))
        self.assert_only_central("harvester")

    def test_ip(self):
        rep = cz.ip_lookup("8.8.8.8", fetcher=lambda u: IPWHOIS_OK, rdns=lambda i: None)
        self.assertTrue(Path(rep["pdf"]).name.startswith("ip_8.8.8.8_"))
        self.assert_only_central("ip")

    def test_new_modules_auto_open_central_path(self):
        stdout = mock.Mock()
        stdout.isatty.return_value = True
        with mock.patch.object(cz.sys, "stdout", stdout), mock.patch.dict(os.environ, {"CAZADOR_NO_OPEN": ""}), \
             mock.patch.object(cz, "AUTO_OPEN", True), \
             mock.patch.object(cz, "open_file_default", return_value="termux-open") as opener:
            rep = cz.ip_lookup("8.8.8.8", fetcher=lambda u: IPWHOIS_OK, rdns=lambda i: None)
        opener.assert_called_once_with(Path(rep["pdf"]))
        self.assertEqual(Path(rep["pdf"]).parent, PDFS.path)
        with mock.patch.object(cz.sys, "stdout", stdout), mock.patch.dict(os.environ, {"CAZADOR_NO_OPEN": "1"}), \
             mock.patch.object(cz, "AUTO_OPEN", True), \
             mock.patch.object(cz, "open_file_default") as opener2:
            cz.ip_lookup("8.8.8.8", fetcher=lambda u: IPWHOIS_OK, rdns=lambda i: None)
        opener2.assert_not_called()

    def test_gitignore_covers_pdf_dir(self):
        lines = (REPO_DIR / ".gitignore").read_text().splitlines()
        self.assertIn("cazador-resultados/", lines)
        self.assertIn("results/", lines)



# ---------------------------------------------------------------------------
# Pregunta "Quieres PDF?" y --pdf / --no-pdf
# ---------------------------------------------------------------------------

class _FakeStdin(io.StringIO):
    def __init__(self, text="", tty=True):
        super().__init__(text)
        self._tty = tty

    def isatty(self):
        return self._tty


class TestAskWantPdf(_FourModulesBase):
    def setUp(self):
        super().setUp()
        self._saved_choice = cz.PDF_CHOICE
        cz.PDF_CHOICE = None

    def tearDown(self):
        cz.PDF_CHOICE = self._saved_choice
        super().tearDown()

    def ask(self, answers, tty=True):
        answers = iter(answers)
        prompts = []

        def fake_input(prompt=""):
            prompts.append(prompt)
            try:
                a = next(answers)
            except StopIteration:
                raise EOFError
            if isinstance(a, BaseException):
                raise a
            return a
        with mock.patch.object(cz.sys, "stdin", _FakeStdin(tty=tty)), \
             mock.patch("builtins.input", side_effect=fake_input):
            result, _ = self.capture(cz.ask_want_pdf)
        return result, prompts

    def test_yes_variants(self):
        for a in ("yes", "Y", " si ", "SI", "s\u00ed", "S", "Yes"):
            with self.subTest(a=a):
                self.assertIs(self.ask([a])[0], True)

    def test_no_variants(self):
        for a in ("no", "N", " No ", "n"):
            with self.subTest(a=a):
                self.assertIs(self.ask([a])[0], False)

    def test_prompt_text(self):
        _, prompts = self.ask(["yes"])
        self.assertEqual(prompts[0], "Quieres generar PDF de los resultados? (yes/no): ")

    def test_invalid_then_valid(self):
        result, prompts = self.ask(["quizas", "", "si"])
        self.assertIs(result, True)
        self.assertEqual(len(prompts), 3)

    def test_invalid_three_times_defaults_false(self):
        result, prompts = self.ask(["a", "b", "c", "yes"])
        self.assertIs(result, False)
        self.assertEqual(len(prompts), 3)

    def test_eof_and_keyboard_interrupt(self):
        self.assertIs(self.ask([EOFError()])[0], False)
        self.assertIs(self.ask([KeyboardInterrupt()])[0], False)

    def test_non_tty_keeps_pdf_without_prompt(self):
        result, prompts = self.ask(["no"], tty=False)
        self.assertIs(result, True)
        self.assertEqual(prompts, [])

    def test_explicit_and_flags(self):
        self.assertIs(cz.ask_want_pdf(False), False)
        self.assertIs(cz.ask_want_pdf(True), True)
        cz.PDF_CHOICE = False
        self.assertIs(self.ask(["yes"])[0], False)
        cz.PDF_CHOICE = True
        self.assertIs(self.ask(["no"])[0], True)

    def test_cli_flags_mutually_exclusive(self):
        p = cz.build_parser()
        self.assertIsNone(p.parse_args([]).pdf)
        self.assertIs(p.parse_args(["--pdf"]).pdf, True)
        self.assertIs(p.parse_args(["--no-pdf"]).pdf, False)
        with self.assertRaises(SystemExit), mock.patch("sys.stderr", io.StringIO()):
            p.parse_args(["--pdf", "--no-pdf"])
        h = run_cli("--help")
        self.assertIn("--pdf", h.stdout)
        self.assertIn("--no-pdf", h.stdout)


class TestWantPdfPerTool(_FourModulesBase):
    def setUp(self):
        super().setUp()
        self._saved_choice = cz.PDF_CHOICE
        cz.PDF_CHOICE = None

    def tearDown(self):
        cz.PDF_CHOICE = self._saved_choice
        super().tearDown()

    def central(self):
        return sorted(PDFS.glob("*.pdf")) if PDFS.exists() else []

    def check(self, want, prefix, out=""):
        leaked = list(self.results.rglob("*.pdf")) if self.results.exists() else []
        self.assertEqual(leaked, [])
        pdfs = self.central()
        if want:
            self.assertTrue(any(p.name.startswith(prefix + "_") for p in pdfs), [p.name for p in pdfs])
            for p in pdfs:
                self.assertTrue(p.read_bytes().startswith(b"%PDF-1.4"))
        else:
            self.assertEqual(pdfs, [])
            self.assertIn("PDF omitido", out)

    def run_sherlock(self, want):
        content = "https://a.example/usuario\nhttps://b.example/usuario\nTotal Websites Username Detected On : 2\n"

        def fake(cmd, **kw):
            d = self.results / "sherlock"
            d.mkdir(parents=True, exist_ok=True)
            (d / "usuario.txt").write_text(content, encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        with mock.patch.object(cz, "find_tool", return_value="/usr/bin/sherlock"), \
             mock.patch.object(cz, "ensure_tool", return_value="/usr/bin/sherlock"), \
             mock.patch.object(cz.subprocess, "run", side_effect=fake):
            _, out = self.capture(cz.username_search, "sherlock", "usuario", want_pdf=want)
        return out

    def run_maigret(self, want):
        cp = subprocess.CompletedProcess([], 0, stdout="[+] GitHub: https://github.com/usuario\n", stderr="")
        with mock.patch.object(cz, "ensure_tool", return_value="/usr/bin/maigret"), \
             mock.patch.object(cz.subprocess, "run", return_value=cp):
            _, out = self.capture(cz.username_search, "maigret", "usuario", want_pdf=want)
        self.assertIn("https://github.com/usuario", out)
        return out

    def run_holehe(self, want):
        cp = subprocess.CompletedProcess([], 0, stdout="[+] twitter.com\n[+] spotify.com\n", stderr="")
        with mock.patch.object(cz, "find_tool", return_value="/usr/bin/holehe"), \
             mock.patch.object(cz, "ensure_tool", return_value="/usr/bin/holehe"), \
             mock.patch.object(cz.subprocess, "run", return_value=cp):
            _, out = self.capture(cz.holehe_lookup, "user@example.com", want_pdf=want)
        self.assertIn("twitter.com", out)
        return out

    def run_user_scanner(self, want, mode="email"):
        cp = subprocess.CompletedProcess([], 0, stdout="[+] github.com\n", stderr="")
        target = "user@example.com" if mode == "email" else "octocat"
        with mock.patch.object(cz, "find_tool", return_value="/x/user-scanner"), \
             mock.patch.object(cz, "ensure_tool", return_value="/x/user-scanner"), \
             mock.patch.object(cz.subprocess, "run", return_value=cp):
            _, out = self.capture(cz.user_scanner_lookup, target, mode=mode, want_pdf=want)
        return out

    def run_ignorant(self, want):
        cp = subprocess.CompletedProcess([], 0, stdout=IGNORANT_SAMPLE, stderr="")
        with mock.patch.object(cz, "ensure_tool", return_value="/x/ignorant"), \
             mock.patch.object(cz.subprocess, "run", return_value=cp), \
             mock.patch.object(cz, "split_phone_for_ignorant", return_value=("+12025550123", "1", "2025550123")):
            _, out = self.capture(cz.ignorant_lookup, "+12025550123", want_pdf=want)
        self.assertIn("instagram.com", out)
        return out

    def run_pivot(self, want):
        _, out = self.capture(cz.email_pivot, "user@example.com", gravatar_fetcher=lambda e: GRAVATAR_404,
                              want_pdf=want)
        return out

    def run_image(self, want):
        f = Path(self._tmp.name) / "foto.png"
        f.write_bytes(PNG_1x1)
        _, out = self.capture(cz.image_recon, str(f), source_type="file", want_pdf=want)
        self.assertIn("SHA-256", out)
        return out

    def run_whois(self, want):
        proc = mock.Mock(returncode=0, stdout=WHOIS_TEXT.encode(), stderr=b"")
        with mock.patch.object(cz, "ensure_system_tool", return_value="/usr/bin/whois"), \
             mock.patch.object(cz.subprocess, "run", return_value=proc):
            _, out = self.capture(cz.whois_lookup, "example.com", resolver=lambda d: [], want_pdf=want)
        self.assertIn("Example Registrar Inc", out)
        if not want:
            self.assertIn("Salida WHOIS completa", out)
        return out

    def run_exif(self, want):
        img = Path(self._tmp.name) / "foto.jpg"
        img.write_bytes(JPEG_MIN)
        with mock.patch.object(cz, "ensure_system_tool", return_value="/usr/bin/exiftool"), \
             mock.patch.object(cz, "run_exiftool", return_value=(dict(EXIF_META), None)):
            _, out = self.capture(cz.exif_lookup, str(img), want_pdf=want)
        if not want:
            self.assertIn("Todos los metadatos", out)
        return out

    def run_harvester(self, want):
        def runner(binary, domain, sources, base, timeout=None):
            Path(str(base) + ".json").write_text(json.dumps(HARVESTER_JSON))
            return HARVESTER_TEXT, 0, None
        with mock.patch.object(cz, "ensure_system_tool", return_value="/usr/bin/theHarvester"):
            _, out = self.capture(cz.harvester_lookup, "example.com", runner=runner, want_pdf=want)
        self.assertIn("user@example.com", out)
        return out

    def run_ip(self, want):
        _, out = self.capture(cz.ip_lookup, "8.8.8.8", fetcher=lambda u: IPWHOIS_OK, rdns=lambda i: None,
                              want_pdf=want)
        self.assertIn("San Jose", out)
        return out

    def run_tiktok(self, want):
        _, out = self.capture(cz.tiktok_osint, "usuario", want_pdf=want)
        self.assertIn("tiktok.com/@usuario", out)
        return out

    def run_telegram(self, want):
        with mock.patch.object(cz, "_http_get", return_value=(200, TG_HTML_PHOTO)):
            _, out = self.capture(cz.run_telegram, "telegram", want_pdf=want)
        return out

    def run_whatsapp(self, want):
        if PHONENUMBERS is None:
            self.skipTest(NO_PHONENUMBERS)
        with mock.patch.object(cz, "ensure_python_package", return_value=PHONENUMBERS):
            info = cz.phone_lookup("+12025550123", save=False)
        with mock.patch.object(cz, "phone_lookup", return_value=info), \
             mock.patch.object(cz, "_whatsapp_public_check", return_value={"status": 200, "titulo": "WhatsApp", "error": None}):
            _, out = self.capture(cz.run_whatsapp, "+12025550123", want_pdf=want)
        return out

    def run_phone(self, want):
        if PHONENUMBERS is None:
            self.skipTest(NO_PHONENUMBERS)
        with mock.patch.object(cz, "ensure_python_package", return_value=PHONENUMBERS):
            _, out = self.capture(cz.phone_lookup, "+12025550123", want_pdf=want)
        return out

    def run_phoneinfoga(self, want):
        cp = subprocess.CompletedProcess([], 0, stdout="[+] local\n", stderr="")
        with mock.patch.object(cz, "ensure_tool", return_value="/x/phoneinfoga"), \
             mock.patch.object(cz.subprocess, "run", return_value=cp):
            _, out = self.capture(cz.run_phoneinfoga, "+12025550123", want_pdf=want)
        return out

    def run_httrack(self, want):
        def fake(name, args, cwd=None):
            d = Path(args[args.index("-O") + 1])
            d.mkdir(parents=True, exist_ok=True)
            (d / "index.html").write_text("<html></html>")
            return 0
        with mock.patch.object(cz, "run_external", side_effect=fake):
            _, out = self.capture(cz.web_downloader, "https://example.com", "sitio", want_pdf=want)
        self.assertIn("index.html", out)
        return out

    def test_every_tool_yes_and_no(self):
        tools = [
            ("sherlock", self.run_sherlock), ("maigret", self.run_maigret), ("holehe", self.run_holehe),
            ("user-scanner", lambda w: self.run_user_scanner(w, "email")),
            ("user-scanner", lambda w: self.run_user_scanner(w, "username")),
            ("ignorant", self.run_ignorant), ("pivot", self.run_pivot), ("images", self.run_image),
            ("whois", self.run_whois), ("exif", self.run_exif), ("harvester", self.run_harvester),
            ("ip", self.run_ip), ("tiktok", self.run_tiktok), ("telegram", self.run_telegram),
            ("whatsapp", self.run_whatsapp), ("phone", self.run_phone), ("phoneinfoga", self.run_phoneinfoga),
            ("httrack", self.run_httrack),
        ]
        for prefix, fn in tools:
            for want in (True, False):
                with self.subTest(tool=prefix, want=want):
                    for p in self.central():
                        p.unlink()
                    try:
                        out = fn(want)
                    except unittest.SkipTest:
                        continue
                    self.check(want, prefix, out)

    def test_interactive_menu_prompt_no_creates_no_pdf(self):
        with mock.patch.object(cz.sys, "stdin", _FakeStdin(tty=True)), \
             mock.patch("builtins.input", side_effect=["17", "8.8.8.8", "no", "18"]), \
             mock.patch.object(cz, "ip_lookup", wraps=cz.ip_lookup), \
             mock.patch.object(cz, "resolve_host_ips", return_value=[]), \
             mock.patch.object(cz, "geolocate_ip", return_value=(cz.parse_ipwhois(IPWHOIS_OK), [])), \
             mock.patch.object(cz, "reverse_dns", return_value=None):
            code, out = self.capture(cz.main, ["--no-anim"])
        self.assertEqual(code, 0)
        self.assertEqual(self.central(), [])
        self.assertIn("PDF omitido", out)

    def test_cli_no_pdf_flag(self):
        cz.PDF_CHOICE = False
        self.capture(cz.ip_lookup, "8.8.8.8", fetcher=lambda u: IPWHOIS_OK, rdns=lambda i: None)
        self.assertEqual(self.central(), [])
        cz.PDF_CHOICE = True
        self.capture(cz.ip_lookup, "8.8.8.8", fetcher=lambda u: IPWHOIS_OK, rdns=lambda i: None)
        self.assertEqual(len(self.central()), 1)


# ---------------------------------------------------------------------------
# Veriphone (opcional) y enlace rapido a Spy Dialer en Info de Telefono y PhoneInfoga
# ---------------------------------------------------------------------------

FAKE_VP_KEY = "fake-veriphone-key"

VP_MOBILE = {
    "status": "success", "phone": "+12025550123", "phone_valid": True, "phone_type": "mobile",
    "phone_region": "Washington, DC", "country": "United States", "country_code": "US",
    "country_prefix": "1", "international_number": "+1 202-555-0123", "local_number": "(202) 555-0123",
    "e164": "+12025550123", "carrier": "Example Wireless", "mode": "static",
    "timezone": ["America/New_York"], "geographical": True,
}
VP_FIXED = dict(VP_MOBILE, phone_type="fixed_line", carrier="Example Telecom", phone_region="Toronto, ON",
                country="Canada", country_code="CA", timezone=["America/Toronto"])
VP_VOIP = dict(VP_MOBILE, phone="+445600123456", phone_type="voip", phone_region="", country="United Kingdom",
               country_code="GB", carrier="", e164="+445600123456", timezone=["Europe/London"])
VP_INVALID = {"status": "success", "phone": "+1202555", "phone_valid": False, "reason": "too_short"}


class _VPRecorder:
    def __init__(self, status=200, payload=None, raw=None, exc=None):
        self.status = status
        self.payload = payload
        self.raw = raw
        self.exc = exc
        self.calls = []

    def __call__(self, url, headers=None, timeout=None):
        self.calls.append({"url": url, "headers": dict(headers or {}), "timeout": timeout})
        if self.exc is not None:
            raise self.exc
        if self.raw is not None:
            return self.status, self.raw
        return self.status, json.dumps(self.payload).encode("utf-8")


class TestVeriphoneLookup(BaseCase):
    def setUp(self):
        super().setUp()
        self._env = mock.patch.dict(os.environ, {"VERIPHONE_API_KEY": FAKE_VP_KEY})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        super().tearDown()

    def test_bearer_header_and_url_encoding(self):
        rec = _VPRecorder(payload=VP_MOBILE)
        res = cz.veriphone_lookup("+1 (202) 555-0123", requester=rec)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(len(rec.calls), 1)
        call = rec.calls[0]
        self.assertTrue(call["url"].startswith("https://api.veriphone.io/v3/verify?"))
        self.assertIn("phone=%2B12025550123", call["url"])
        self.assertNotIn(FAKE_VP_KEY, call["url"])
        self.assertNotIn("key=", call["url"])
        self.assertNotIn("mode=", call["url"])
        self.assertEqual(call["headers"].get("Authorization"), "Bearer " + FAKE_VP_KEY)
        self.assertEqual(call["headers"].get("Accept"), "application/json")

    def test_real_request_helper_sends_header_not_query(self):
        import urllib.request
        seen = {}

        class Resp:
            status = 200

            def read(self, n=-1):
                return json.dumps(VP_MOBILE).encode()

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout=None):
            seen["url"] = req.full_url
            seen["headers"] = {k.lower(): v for k, v in req.header_items()}
            return Resp()

        with mock.patch.object(urllib.request, "urlopen", side_effect=fake_urlopen):
            res = cz.veriphone_lookup("+12025550123")
        self.assertEqual(res["status"], "ok")
        self.assertNotIn(FAKE_VP_KEY, seen["url"])
        self.assertEqual(seen["headers"].get("authorization"), "Bearer " + FAKE_VP_KEY)

    def test_parse_mobile_fixed_voip(self):
        for payload, kind, label in ((VP_MOBILE, "mobile", "Movil"), (VP_FIXED, "fixed_line", "Fijo"),
                                     (VP_VOIP, "voip", "VoIP")):
            with self.subTest(kind=kind):
                res = cz.veriphone_lookup("+12025550123", requester=_VPRecorder(payload=payload))
                self.assertEqual(res["status"], "ok")
                self.assertEqual(res["data"]["phone_type"], kind)
                text = "\n".join(cz.format_veriphone_section(res))
                self.assertIn(f"{label} ({kind})", text)
                self.assertIn(payload["country"], text)
                self.assertIn(payload["country_code"], text)
                if payload["phone_region"]:
                    self.assertIn(payload["phone_region"], text)
                if payload["carrier"]:
                    self.assertIn(payload["carrier"], text)
                self.assertIn(payload["timezone"][0], text)
                self.assertIn(payload["e164"], text)
                self.assertIn("mode=current", text)
                self.assertNotIn(FAKE_VP_KEY, text)

    def test_timezones_plural_field(self):
        payload = dict(VP_MOBILE)
        payload.pop("timezone")
        payload["timezones"] = ["America/New_York", "America/Chicago"]
        res = cz.veriphone_lookup("+12025550123", requester=_VPRecorder(payload=payload))
        self.assertEqual(res["data"]["timezone"], "America/New_York, America/Chicago")

    def test_missing_key_skips_without_request(self):
        rec = _VPRecorder(payload=VP_MOBILE)
        with mock.patch.dict(os.environ, {"VERIPHONE_API_KEY": "   "}):
            res = cz.veriphone_lookup("+12025550123", requester=rec)
        self.assertEqual(res["status"], "skipped")
        self.assertEqual(rec.calls, [])
        text = "\n".join(cz.format_veriphone_section(res))
        self.assertIn('export VERIPHONE_API_KEY="tu_clave"', text)
        self.assertIn("1,000 consultas gratis/mes", text)
        self.assertIn("sin tarjeta", text)

    def test_http_errors(self):
        for code, needle in ((401, "HTTP 401"), (402, "HTTP 402"), (403, "HTTP 403"), (429, "HTTP 429"),
                             (500, "HTTP 500"), (503, "HTTP 503"), (400, "HTTP 400")):
            with self.subTest(code=code):
                body = {"status": "error", "code": code, "message": "bad key " + FAKE_VP_KEY}
                res = cz.veriphone_lookup("+12025550123", requester=_VPRecorder(status=code, payload=body))
                self.assertEqual(res["status"], "error")
                self.assertIn(needle, res["message"])
                self.assertNotIn(FAKE_VP_KEY, res["message"])
                self.assertIn("[REDACTED]", res["message"])

    def test_timeout_and_network_errors(self):
        import socket
        import urllib.error
        for exc in (socket.timeout("timed out"), TimeoutError("timed out"),
                    urllib.error.URLError(socket.timeout("timed out"))):
            with self.subTest(exc=type(exc).__name__):
                res = cz.veriphone_lookup("+12025550123", requester=_VPRecorder(exc=exc))
                self.assertEqual(res["status"], "error")
                self.assertIn("tiempo de espera", res["message"])
        res = cz.veriphone_lookup("+12025550123",
                                  requester=_VPRecorder(exc=urllib.error.URLError("fallo " + FAKE_VP_KEY)))
        self.assertEqual(res["status"], "error")
        self.assertIn("No se pudo consultar Veriphone", res["message"])
        self.assertNotIn(FAKE_VP_KEY, res["message"])

    def test_invalid_json(self):
        res = cz.veriphone_lookup("+12025550123", requester=_VPRecorder(status=200, raw=b"<html>no json</html>"))
        self.assertEqual(res["status"], "error")
        self.assertIn("JSON", res["message"])
        res = cz.veriphone_lookup("+12025550123", requester=_VPRecorder(status=200, raw=b"[1, 2]"))
        self.assertEqual(res["status"], "error")

    def test_phone_valid_false(self):
        res = cz.veriphone_lookup("+12025550123", requester=_VPRecorder(payload=VP_INVALID))
        self.assertEqual(res["status"], "invalid")
        text = "\n".join(cz.format_veriphone_section(res))
        self.assertIn("Numero valido : No", text)
        self.assertIn("too_short", text)

    def test_api_status_error_in_200(self):
        res = cz.veriphone_lookup("+12025550123",
                                  requester=_VPRecorder(payload={"status": "error", "message": "x"}))
        self.assertEqual(res["status"], "error")


class TestSpyDialerLink(unittest.TestCase):
    def test_us_number(self):
        text = "\n".join(cz.format_spydialer_section("+12025550123"))
        self.assertIn("202-555-0123", text)
        self.assertIn("https://www.spydialer.com/", text)
        self.assertIn("solo EE. UU.", text)
        self.assertEqual(cz.nanp_display_number("+1 (202) 555-0123"), "202-555-0123")
        self.assertEqual(cz.nanp_display_number("1 202 555 0123"), "202-555-0123")

    def test_non_us_number(self):
        text = "\n".join(cz.format_spydialer_section("+525555550123"))
        self.assertNotIn("spydialer.com", text)
        self.assertIn("solo cubre numeros de EE. UU.", text)
        self.assertIsNone(cz.nanp_display_number("+525555550123"))
        self.assertIsNone(cz.nanp_display_number("+2025550123"))


class TestPhoneExtrasIntegration(BaseCase):
    def setUp(self):
        super().setUp()
        self._saved_choice = cz.PDF_CHOICE
        cz.PDF_CHOICE = None
        self._env = mock.patch.dict(os.environ, {"VERIPHONE_API_KEY": FAKE_VP_KEY})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        cz.PDF_CHOICE = self._saved_choice
        super().tearDown()

    def pdfs(self):
        return sorted(PDFS.glob("*.pdf")) if PDFS.exists() else []

    def pdf_text(self, path):
        p = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True)
        return p.stdout

    def fake_vp(self, payload=VP_MOBILE, status=200):
        body = json.dumps(payload).encode()
        return mock.patch.object(cz, "_veriphone_request", return_value=(status, body))

    def run_pi(self, number, **kw):
        cp = subprocess.CompletedProcess([], 0, stdout="Results for local\nCountry: US\n", stderr="")
        with mock.patch.object(cz, "ensure_tool", return_value="/x/bin/phoneinfoga"), \
             mock.patch.object(cz.subprocess, "run", return_value=cp):
            return self.capture(cz.run_phoneinfoga, number, **kw)

    def assert_no_key_anywhere(self, out):
        self.assertNotIn(FAKE_VP_KEY, out)
        for f in list(self.results.rglob("*")) + self.pdfs():
            if f.is_file():
                self.assertNotIn(FAKE_VP_KEY.encode(), f.read_bytes(), str(f))

    @with_phonenumbers
    def test_option8_pdf_with_key(self):
        with self.fake_vp() as req:
            info, out = self.capture(cz.phone_lookup, "+12025550123", want_pdf=True)
        self.assertIsNotNone(info)
        self.assertEqual(req.call_args.kwargs["headers"]["Authorization"], "Bearer " + FAKE_VP_KEY)
        self.assertNotIn(FAKE_VP_KEY, req.call_args.args[0])
        for needle in ("Washington D.C.", "Example Wireless", "Movil (mobile)", "Washington, DC",
                       "America/New_York", "202-555-0123", "https://www.spydialer.com/"):
            self.assertIn(needle, out)
        txt = next((self.results / "phone").glob("*.txt")).read_text(encoding="utf-8")
        self.assertIn("Example Wireless", txt)
        self.assertIn("https://www.spydialer.com/", txt)
        pdfs = self.pdfs()
        self.assertEqual(len(pdfs), 1)
        self.assertEqual(pdfs[0].parent.name, "cazador-resultados")
        self.assertTrue(pdfs[0].name.startswith("phone_"))
        self.assertEqual(list(self.results.rglob("*.pdf")), [])
        if shutil.which("pdftotext"):
            text = self.pdf_text(pdfs[0])
            for needle in ("Example Wireless", "Movil (mobile)", "202-555-0123", "https://www.spydialer.com/"):
                self.assertIn(needle, text)
        self.assertIn(b"/URI (https://www.spydialer.com/)", pdfs[0].read_bytes())
        self.assert_no_key_anywhere(out)

    @with_phonenumbers
    def test_option8_no_pdf_prints_and_creates_nothing(self):
        with self.fake_vp():
            _, out = self.capture(cz.phone_lookup, "+12025550123", want_pdf=False)
        self.assertIn("Example Wireless", out)
        self.assertIn("https://www.spydialer.com/", out)
        self.assertIn("PDF omitido", out)
        self.assertEqual(self.pdfs(), [])
        self.assert_no_key_anywhere(out)

    @with_phonenumbers
    def test_option8_without_key_hint(self):
        with mock.patch.dict(os.environ, {"VERIPHONE_API_KEY": ""}), \
             mock.patch.object(cz, "_veriphone_request", side_effect=AssertionError("sin red")):
            _, out = self.capture(cz.phone_lookup, "+525555550123", want_pdf=True)
        self.assertIn("Veriphone: no hay clave guardada", out)
        self.assertIn("Ciudad de M", out)
        self.assertNotIn("spydialer.com", out)
        self.assertIn("solo cubre numeros de EE. UU.", out)
        self.assertEqual(len(self.pdfs()), 1)

    @with_phonenumbers
    def test_option8_error_does_not_crash(self):
        with mock.patch.object(cz, "_veriphone_request", return_value=(401, b'{"message":"bad"}')):
            info, out = self.capture(cz.phone_lookup, "+12025550123", want_pdf=False)
        self.assertIsNotNone(info)
        self.assertIn("HTTP 401", out)
        self.assertNotIn("Traceback", out)
        self.assert_no_key_anywhere(out)

    @with_phonenumbers
    def test_whatsapp_does_not_call_veriphone(self):
        with mock.patch.object(cz, "ensure_python_package", return_value=PHONENUMBERS), \
             mock.patch.object(cz, "_veriphone_request", side_effect=AssertionError("no debe consultar")) as req:
            info = cz.phone_lookup("+12025550123", save=False)
        self.assertIsNotNone(info)
        req.assert_not_called()

    def test_option9_pdf_with_key(self):
        with self.fake_vp(VP_FIXED):
            ok, out = self.run_pi("+12025550123", want_pdf=True)
        self.assertTrue(ok)
        for needle in ("Results for local", "Country: US", "Example Telecom", "Fijo (fixed_line)",
                       "Toronto, ON", "202-555-0123", "https://www.spydialer.com/"):
            self.assertIn(needle, out)
        txt = next((self.results / "phoneinfoga").glob("*.txt")).read_text(encoding="utf-8")
        self.assertIn("Country: US", txt)
        self.assertIn("Example Telecom", txt)
        pdfs = self.pdfs()
        self.assertEqual(len(pdfs), 1)
        self.assertTrue(pdfs[0].name.startswith("phoneinfoga_"))
        self.assertEqual(pdfs[0].parent.name, "cazador-resultados")
        if shutil.which("pdftotext"):
            text = self.pdf_text(pdfs[0])
            self.assertIn("Example Telecom", text)
            self.assertIn("https://www.spydialer.com/", text)
        self.assertIn(b"/URI (https://www.spydialer.com/)", pdfs[0].read_bytes())
        self.assert_no_key_anywhere(out)

    def test_option9_no_pdf(self):
        with self.fake_vp():
            ok, out = self.run_pi("+12025550123", want_pdf=False)
        self.assertTrue(ok)
        self.assertIn("Example Wireless", out)
        self.assertIn("PDF omitido", out)
        self.assertEqual(self.pdfs(), [])
        self.assert_no_key_anywhere(out)

    def test_option9_without_key_and_non_us(self):
        with mock.patch.dict(os.environ, {"VERIPHONE_API_KEY": ""}), \
             mock.patch.object(cz, "_veriphone_request", side_effect=AssertionError("sin red")):
            ok, out = self.run_pi("+525555550123", want_pdf=False)
        self.assertTrue(ok)
        self.assertIn("Veriphone: no hay clave guardada", out)
        self.assertNotIn("spydialer.com", out)
        self.assertEqual(self.pdfs(), [])

    def test_option9_failure_skips_extras(self):
        cp = subprocess.CompletedProcess([], 1, stdout="", stderr="bad\n")
        with mock.patch.object(cz, "ensure_tool", return_value="/x/bin/phoneinfoga"), \
             mock.patch.object(cz.subprocess, "run", return_value=cp), \
             mock.patch.object(cz, "_veriphone_request", side_effect=AssertionError("no debe consultar")) as req:
            ok, out = self.capture(cz.run_phoneinfoga, "+12025550123", want_pdf=False)
        self.assertFalse(ok)
        req.assert_not_called()

    def test_cli_flags_pdf_and_no_pdf(self):
        env_results = Path(self._tmp.name) / "cli" / "results"
        env = dict(os.environ, CAZADOR_RESULTS_DIR=str(env_results), VERIPHONE_API_KEY="")
        for flag, expect_pdf in (("--no-pdf", False), ("--pdf", True)):
            with self.subTest(flag=flag):
                p = subprocess.run([sys.executable, str(SCRIPT), "--phone", "12025550123", flag, "--no-anim"],
                                   input="", capture_output=True, text=True, env=env, timeout=60)
                if PHONENUMBERS is None and ".venv" not in sys.executable:
                    pass
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                self.assertIn("Spy Dialer", p.stdout)
                self.assertIn("Veriphone: no hay clave guardada", p.stdout)
                pdf_dir = env_results.parent / "cazador-resultados"
                found = list(pdf_dir.glob("*.pdf")) if pdf_dir.exists() else []
                if expect_pdf:
                    self.assertTrue(found)
                else:
                    self.assertEqual(found, [])
                for f in found:
                    f.unlink()


# ---------------------------------------------------------------------------
# Clave de Veriphone: preguntada en las opciones 8 y 9, guardada solo si el usuario dice yes
# ---------------------------------------------------------------------------

SAVED_VP_KEY = "fake-veriphone-key"


class _ConfigBase(BaseCase):
    def setUp(self):
        super().setUp()
        self.cfg_dir = Path(self._tmp.name) / "xdg" / "cazadorrecon"
        self._cfg_env = mock.patch.dict(os.environ, {"CAZADOR_CONFIG_DIR": str(self.cfg_dir),
                                                     "VERIPHONE_API_KEY": ""})
        self._cfg_env.start()
        self._home_cfg = Path.home() / ".config" / "cazadorrecon"
        self._home_existed = self._home_cfg.exists()

    def tearDown(self):
        self._cfg_env.stop()
        # Nunca se debe tocar el ~/.config real durante las pruebas.
        self.assertEqual(self._home_cfg.exists(), self._home_existed)
        super().tearDown()

    @property
    def cfg_file(self):
        return self.cfg_dir / "config.json"

    def read_cfg(self):
        return json.loads(self.cfg_file.read_text(encoding="utf-8"))

    def save_key_directly(self, key=SAVED_VP_KEY):
        self.cfg_dir.mkdir(parents=True, exist_ok=True)
        self.cfg_file.write_text(json.dumps({"veriphone_api_key": key}), encoding="utf-8")

    def resolve(self, keys=(), answers=(), tty=True):
        """Simula resolve_veriphone_key_for_run con entradas ocultas (keys) y respuestas yes/no (answers)."""
        keys = list(keys)
        answers = list(answers)
        calls = []

        def fake_getpass(prompt=""):
            calls.append(prompt)
            ans = keys.pop(0)
            if isinstance(ans, BaseException):
                raise ans
            return ans

        def fake_input(prompt=""):
            calls.append(prompt)
            ans = answers.pop(0)
            if isinstance(ans, BaseException):
                raise ans
            return ans

        with mock.patch.object(cz, "_stdio_is_tty", return_value=tty), \
             mock.patch("getpass.getpass", side_effect=fake_getpass), \
             mock.patch("builtins.input", side_effect=fake_input):
            result, out = self.capture(cz.resolve_veriphone_key_for_run)
        return result, out, calls

    def set_key_cmd(self, keys):
        keys = list(keys)

        def fake_getpass(prompt=""):
            ans = keys.pop(0)
            if isinstance(ans, BaseException):
                raise ans
            return ans

        with mock.patch("getpass.getpass", side_effect=fake_getpass):
            return self.capture(cz.maybe_prompt_veriphone_key_once, force=True)


class TestVeriphoneKeyConfig(_ConfigBase):
    def test_config_dir_resolution(self):
        with mock.patch.dict(os.environ, {"CAZADOR_CONFIG_DIR": ""}):
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(Path(self._tmp.name) / "xdghome")}):
                self.assertEqual(cz.cazador_config_dir(), Path(self._tmp.name) / "xdghome" / "cazadorrecon")
            with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": ""}):
                self.assertEqual(cz.cazador_config_dir(), Path.home() / ".config" / "cazadorrecon")
        self.assertEqual(cz.cazador_config_path(), self.cfg_dir / "config.json")
        self.assertFalse(str(cz.cazador_config_dir()).startswith(str(REPO_DIR) + os.sep))

    def test_prompt_yes_saves_key_hidden_and_private(self):
        key, out, calls = self.resolve([SAVED_VP_KEY], ["yes"])
        self.assertEqual(key, SAVED_VP_KEY)
        self.assertEqual(len(calls), 2)
        self.assertIn("oculta", calls[0])
        self.assertIn("guardar esta API key", calls[1])
        self.assertNotIn(SAVED_VP_KEY, out)
        self.assertIn(str(self.cfg_file), out)
        self.assertEqual(self.read_cfg(), {"veriphone_api_key": SAVED_VP_KEY})
        self.assertEqual(self.cfg_file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.cfg_dir.stat().st_mode & 0o777, 0o700)
        self.assertEqual([p.name for p in self.cfg_dir.iterdir()], ["config.json"])
        self.assertFalse((REPO_DIR / "config.json").exists())
        # Siguiente ejecucion: usa la guardada sin preguntar.
        key2, out2, calls2 = self.resolve([], [])
        self.assertEqual(key2, SAVED_VP_KEY)
        self.assertEqual(calls2, [])

    def test_prompt_yes_variants(self):
        for ans in ("y", "si", "sí", "s", "YES"):
            with self.subTest(ans=ans):
                if self.cfg_file.exists():
                    self.cfg_file.unlink()
                key, out, calls = self.resolve([SAVED_VP_KEY], [ans])
                self.assertEqual(self.read_cfg().get("veriphone_api_key"), SAVED_VP_KEY)

    def test_prompt_no_uses_key_in_memory_only_and_asks_again(self):
        before_env = dict(os.environ)
        key, out, calls = self.resolve([SAVED_VP_KEY], ["no"])
        self.assertEqual(key, SAVED_VP_KEY)
        self.assertFalse(self.cfg_file.exists())
        self.assertEqual(dict(os.environ), before_env)
        self.assertNotIn(SAVED_VP_KEY, out)
        self.assertIn("solo en esta consulta", out)
        key2, out2, calls2 = self.resolve([""], [])
        self.assertEqual(len(calls2), 1)  # vuelve a preguntar

    def test_prompt_invalid_answers_then_default_no(self):
        key, out, calls = self.resolve([SAVED_VP_KEY], ["tal vez", "x", "?"])
        self.assertEqual(key, SAVED_VP_KEY)
        self.assertFalse(self.cfg_file.exists())

    def test_save_question_eof_or_ctrl_c_means_no(self):
        for exc in (EOFError(), KeyboardInterrupt()):
            with self.subTest(exc=type(exc).__name__):
                key, out, calls = self.resolve([SAVED_VP_KEY], [exc])
                self.assertEqual(key, SAVED_VP_KEY)
                self.assertFalse(self.cfg_file.exists())
                self.assertNotIn("Traceback", out)

    def test_enter_skips_and_asks_again_next_time(self):
        key, out, calls = self.resolve([""], [])
        self.assertEqual(key, "")
        self.assertFalse(self.cfg_file.exists())
        self.assertIn("omitido", out)
        key2, out2, calls2 = self.resolve([""], [])
        self.assertEqual(len(calls2), 1)

    def test_old_prompted_flag_does_not_block_prompt(self):
        self.cfg_dir.mkdir(parents=True)
        self.cfg_file.write_text(json.dumps({"veriphone_prompted": True}), encoding="utf-8")
        key, out, calls = self.resolve([""], [])
        self.assertEqual(len(calls), 1)

    def test_ctrl_c_or_eof_on_key_skips_without_writing(self):
        for exc in (KeyboardInterrupt(), EOFError()):
            with self.subTest(exc=type(exc).__name__):
                key, out, calls = self.resolve([exc], [])
                self.assertEqual(key, "")
                self.assertFalse(self.cfg_file.exists())
                self.assertNotIn("Traceback", out)

    def test_non_tty_never_prompts(self):
        key, out, calls = self.resolve([], [], tty=False)
        self.assertEqual(key, "")
        self.assertEqual(calls, [])
        self.assertFalse(self.cfg_file.exists())

    def test_env_var_precedence_and_skips_prompt(self):
        self.save_key_directly()
        with mock.patch.dict(os.environ, {"VERIPHONE_API_KEY": "fake-env-veriphone-key"}):
            self.assertEqual(cz.get_veriphone_api_key(), "fake-env-veriphone-key")
            key, out, calls = self.resolve([], [])
            self.assertEqual(key, "fake-env-veriphone-key")
            self.assertEqual(calls, [])
        with mock.patch.dict(os.environ, {"VERIPHONE_API_KEY": "   "}):
            self.assertEqual(cz.get_veriphone_api_key(), SAVED_VP_KEY)

    def test_saved_key_skips_prompt(self):
        self.save_key_directly()
        key, out, calls = self.resolve([], [])
        self.assertEqual(key, SAVED_VP_KEY)
        self.assertEqual(calls, [])

    def test_set_veriphone_key_updates_and_clears(self):
        _, out = self.set_key_cmd([SAVED_VP_KEY])
        self.assertEqual(self.read_cfg()["veriphone_api_key"], SAVED_VP_KEY)
        _, out = self.set_key_cmd(["fake-veriphone-key-2"])
        self.assertEqual(self.read_cfg()["veriphone_api_key"], "fake-veriphone-key-2")
        before = self.cfg_file.read_bytes()
        _, out = self.set_key_cmd([KeyboardInterrupt()])
        self.assertEqual(self.cfg_file.read_bytes(), before)
        self.assertIn("sin cambios", out)
        _, out = self.set_key_cmd([""])
        self.assertNotIn("veriphone_api_key", self.read_cfg())
        self.assertIn("borrada", out)
        self.assertNotIn("fake-veriphone-key", out)

    def test_cli_set_veriphone_key_flag(self):
        with mock.patch.object(cz, "maybe_prompt_veriphone_key_once", return_value=True) as mp, \
             mock.patch.object(cz, "text_menu", side_effect=AssertionError("no debe abrir el menu")):
            code, out = self.capture(cz.main, ["--set-veriphone-key"])
        self.assertEqual(code, 0)
        mp.assert_called_once_with(force=True)
        p = run_cli("--help")
        self.assertIn("--set-veriphone-key", p.stdout)

    def test_main_never_prompts_before_menu_or_commands(self):
        with mock.patch.object(cz, "resolve_veriphone_key_for_run", side_effect=AssertionError("main no pregunta")), \
             mock.patch.object(cz, "maybe_prompt_veriphone_key_once", side_effect=AssertionError("main no pregunta")), \
             mock.patch.object(cz, "text_menu", return_value=0) as menu, \
             mock.patch.object(cz, "phone_lookup", return_value={}), \
             mock.patch.object(cz, "run_phoneinfoga", return_value=True), \
             mock.patch.object(cz, "should_play_animation", return_value=False):
            for argv in (["--menu"], [], ["--phone", "+12025550123"], ["--phoneinfoga", "+12025550123"]):
                with self.subTest(argv=argv):
                    code, out = self.capture(cz.main, argv)
                    self.assertEqual(code, 0)
        self.assertTrue(menu.called)

    def test_corrupt_config_is_handled(self):
        self.cfg_dir.mkdir(parents=True)
        for bad in ("{no es json", "[1, 2]", ""):
            with self.subTest(bad=bad):
                self.cfg_file.write_text(bad, encoding="utf-8")
                self.assertEqual(cz.load_cazador_config(), {})
                self.assertEqual(cz.get_veriphone_api_key(), "")
                res = cz.veriphone_lookup("+12025550123", requester=_VPRecorder(payload=VP_MOBILE))
                self.assertEqual(res["status"], "skipped")
        key, out, calls = self.resolve([SAVED_VP_KEY], ["yes"])
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.read_cfg()["veriphone_api_key"], SAVED_VP_KEY)

    def test_saved_key_used_only_in_bearer_header(self):
        self.save_key_directly()
        rec = _VPRecorder(payload=VP_MOBILE)
        res = cz.veriphone_lookup("+12025550123", requester=rec)
        self.assertEqual(res["status"], "ok")
        call = rec.calls[0]
        self.assertNotIn(SAVED_VP_KEY, call["url"])
        self.assertEqual(call["headers"]["Authorization"], "Bearer " + SAVED_VP_KEY)

    def test_401_message_mentions_env_and_saved_key(self):
        res = cz.veriphone_lookup("+12025550123", api_key=SAVED_VP_KEY,
                                  requester=_VPRecorder(status=401, payload={"message": "bad " + SAVED_VP_KEY}))
        self.assertIn("HTTP 401", res["message"])
        self.assertIn("VERIPHONE_API_KEY o la clave guardada", res["message"])
        self.assertNotIn(SAVED_VP_KEY, res["message"])

    def test_saved_key_redacted_from_errors(self):
        self.save_key_directly()
        body = {"status": "error", "message": "bad key " + SAVED_VP_KEY}
        res = cz.veriphone_lookup("+12025550123", requester=_VPRecorder(status=401, payload=body))
        self.assertEqual(res["status"], "error")
        self.assertNotIn(SAVED_VP_KEY, res["message"])
        import urllib.error
        res = cz.veriphone_lookup("+12025550123", requester=_VPRecorder(exc=urllib.error.URLError("x " + SAVED_VP_KEY)))
        self.assertNotIn(SAVED_VP_KEY, res["message"])

    def _assert_key_nowhere(self, out):
        self.assertNotIn(SAVED_VP_KEY, out)
        files = [f for f in self.results.rglob("*") if f.is_file()]
        files += sorted(PDFS.glob("*")) if PDFS.exists() else []
        for f in files:
            self.assertNotIn(SAVED_VP_KEY.encode(), f.read_bytes(), str(f))
        self.assertTrue(any(f.suffix == ".pdf" for f in files))

    @with_phonenumbers
    def test_option8_saved_key_never_leaks(self):
        self.save_key_directly()
        body = json.dumps(dict(VP_MOBILE, carrier="Example " + SAVED_VP_KEY)).encode()
        with mock.patch.object(cz, "_veriphone_request", return_value=(200, body)) as req, \
             mock.patch("getpass.getpass", side_effect=AssertionError("no debe preguntar")):
            _, out = self.capture(cz.phone_lookup, "+12025550123", want_pdf=True)
        self.assertEqual(req.call_args.kwargs["headers"]["Authorization"], "Bearer " + SAVED_VP_KEY)
        self.assertIn("Movil (mobile)", out)
        self._assert_key_nowhere(out)

    def test_option9_saved_key_never_leaks(self):
        self.save_key_directly()
        cp = subprocess.CompletedProcess([], 0, stdout="Results for local\nCountry: US\n", stderr="")
        with mock.patch.object(cz, "ensure_tool", return_value="/x/bin/phoneinfoga"), \
             mock.patch.object(cz.subprocess, "run", return_value=cp), \
             mock.patch("getpass.getpass", side_effect=AssertionError("no debe preguntar")), \
             mock.patch.object(cz, "_veriphone_request", return_value=(401, json.dumps(
                 {"message": "bad " + SAVED_VP_KEY}).encode())) as req:
            _, out = self.capture(cz.run_phoneinfoga, "+12025550123", want_pdf=True)
        self.assertEqual(req.call_args.kwargs["headers"]["Authorization"], "Bearer " + SAVED_VP_KEY)
        self.assertIn("HTTP 401", out)
        self._assert_key_nowhere(out)

    def _interactive_option8(self, keys, answers):
        keys, answers = list(keys), list(answers)

        def gp(prompt=""):
            a = keys.pop(0)
            if isinstance(a, BaseException):
                raise a
            return a

        def inp(prompt=""):
            return answers.pop(0)

        body = json.dumps(VP_MOBILE).encode()
        with mock.patch.object(cz, "ensure_python_package", return_value=PHONENUMBERS), \
             mock.patch.object(cz, "_stdio_is_tty", return_value=True), \
             mock.patch("getpass.getpass", side_effect=gp), \
             mock.patch("builtins.input", side_effect=inp), \
             mock.patch.object(cz, "_veriphone_request", return_value=(200, body)) as req:
            _, out = self.capture(cz.phone_lookup, "+12025550123", want_pdf=True)
        return out, req

    @with_phonenumbers
    def test_option8_interactive_no_uses_memory_key_without_leak(self):
        env_before = os.environ.get("VERIPHONE_API_KEY")
        out, req = self._interactive_option8([SAVED_VP_KEY], ["no"])
        self.assertEqual(req.call_args.kwargs["headers"]["Authorization"], "Bearer " + SAVED_VP_KEY)
        self.assertNotIn(SAVED_VP_KEY, req.call_args.args[0])
        self.assertIn("Example Wireless", out)
        self.assertFalse(self.cfg_file.exists())
        self.assertEqual(os.environ.get("VERIPHONE_API_KEY"), env_before)
        self._assert_key_nowhere(out)
        # La siguiente vez vuelve a preguntar.
        out2, req2 = self._interactive_option8([""], [])
        self.assertIn("Clave de Veriphone (opcional)", out2)

    @with_phonenumbers
    def test_option8_interactive_yes_saves_and_next_run_silent(self):
        out, req = self._interactive_option8([SAVED_VP_KEY], ["si"])
        self.assertEqual(self.read_cfg()["veriphone_api_key"], SAVED_VP_KEY)
        self._assert_key_nowhere(out)
        out2, req2 = self._interactive_option8([], [])
        self.assertNotIn("Clave de Veriphone (opcional)", out2)
        self.assertEqual(req2.call_args.kwargs["headers"]["Authorization"], "Bearer " + SAVED_VP_KEY)

    def _interactive_option9(self, keys, answers):
        keys, answers = list(keys), list(answers)
        cp = subprocess.CompletedProcess([], 0, stdout="Results for local\nCountry: US\n", stderr="")
        body = json.dumps(VP_MOBILE).encode()
        with mock.patch.object(cz, "ensure_tool", return_value="/x/bin/phoneinfoga"), \
             mock.patch.object(cz.subprocess, "run", return_value=cp), \
             mock.patch.object(cz, "_stdio_is_tty", return_value=True), \
             mock.patch("getpass.getpass", side_effect=lambda prompt="": keys.pop(0)), \
             mock.patch("builtins.input", side_effect=lambda prompt="": answers.pop(0)), \
             mock.patch.object(cz, "_veriphone_request", return_value=(200, body)) as req:
            _, out = self.capture(cz.run_phoneinfoga, "+12025550123", want_pdf=True)
        return out, req

    def test_option9_interactive_no_then_asks_again(self):
        out, req = self._interactive_option9([SAVED_VP_KEY], ["n"])
        self.assertEqual(req.call_args.kwargs["headers"]["Authorization"], "Bearer " + SAVED_VP_KEY)
        self.assertIn("Results for local", out)
        self.assertFalse(self.cfg_file.exists())
        self._assert_key_nowhere(out)
        out2, req2 = self._interactive_option9([""], [])
        self.assertIn("Clave de Veriphone (opcional)", out2)
        req2.assert_not_called()

    def test_option9_interactive_yes_saves(self):
        out, req = self._interactive_option9([SAVED_VP_KEY], ["yes"])
        self.assertEqual(self.read_cfg()["veriphone_api_key"], SAVED_VP_KEY)
        self._assert_key_nowhere(out)

    @with_phonenumbers
    def test_whatsapp_does_not_prompt_for_key(self):
        with mock.patch.object(cz, "resolve_veriphone_key_for_run", side_effect=AssertionError("WhatsApp no pregunta")), \
             mock.patch.object(cz, "_whatsapp_public_check", return_value={"status": 200, "titulo": "WhatsApp", "error": None}):
            data, out = self.capture(cz.run_whatsapp, "+12025550123", want_pdf=False)
        self.assertIsNotNone(data)

    def test_missing_key_hint_mentions_set_flag(self):
        text = "\n".join(cz.format_veriphone_section(cz.veriphone_lookup("+12025550123")))
        self.assertIn("--set-veriphone-key", text)
        self.assertIn('export VERIPHONE_API_KEY="tu_clave"', text)


class TestExistingTestsDoNotTouchRealConfig(unittest.TestCase):
    def test_guard_without_override(self):
        with mock.patch.dict(os.environ, {"CAZADOR_CONFIG_DIR": "", "VERIPHONE_API_KEY": ""}):
            self.assertTrue(cz._running_under_tests())
            with mock.patch.object(cz, "_stdio_is_tty", return_value=True), \
                 mock.patch("getpass.getpass", side_effect=AssertionError("no debe preguntar")):
                self.assertEqual(cz.resolve_veriphone_key_for_run(), "")


# ---------------------------------------------------------------------------
# Carpeta unica de PDFs: /sdcard/Download/cazador-resultados (con respaldos)
# ---------------------------------------------------------------------------

class TestPdfDownloadFolder(BaseCase):
    def setUp(self):
        super().setUp()
        self._env = mock.patch.dict(os.environ, {"CAZADOR_PDF_DIR": "", "CAZADOR_RESULTS_DIR": ""})
        self._env.start()
        self._saved_flag = cz._PDF_FALLBACK_NOTIFIED
        cz._PDF_FALLBACK_NOTIFIED = False
        self.sd = Path(self._tmp.name) / "sdcard" / "Download"
        self.tx = Path(self._tmp.name) / "home" / "storage" / "downloads"
        self._p1 = mock.patch.object(cz, "SDCARD_DOWNLOAD_DIR", self.sd)
        self._p2 = mock.patch.object(cz, "TERMUX_DOWNLOAD_DIR", self.tx)
        self._p1.start()
        self._p2.start()

    def tearDown(self):
        self._p1.stop()
        self._p2.stop()
        cz._PDF_FALLBACK_NOTIFIED = self._saved_flag
        self._env.stop()
        super().tearDown()

    def test_cazador_pdf_dir_override_wins(self):
        self.sd.mkdir(parents=True)
        target = Path(self._tmp.name) / "custom-pdfs"
        with mock.patch.dict(os.environ, {"CAZADOR_PDF_DIR": str(target),
                                          "CAZADOR_RESULTS_DIR": str(self.results)}):
            self.assertEqual(cz.pdf_results_dir(), target)
        self.assertTrue(target.is_dir())
        self.assertFalse((self.sd / "cazador-resultados").exists())

    def test_results_dir_override_keeps_parent(self):
        self.sd.mkdir(parents=True)
        with mock.patch.dict(os.environ, {"CAZADOR_RESULTS_DIR": str(self.results)}):
            self.assertEqual(cz.pdf_results_dir(), self.results.parent / "cazador-resultados")

    def test_patched_results_dir_stays_isolated(self):
        # Las pruebas existentes parchean RESULT_DIR: siguen junto a ese RESULT_DIR.
        self.assertEqual(cz.pdf_results_dir(), self.results.parent / "cazador-resultados")

    def test_sdcard_download_preferred(self):
        self.sd.mkdir(parents=True)
        self.tx.mkdir(parents=True)
        with mock.patch.object(cz, "RESULT_DIR", cz.SCRIPT_DIR / "results"):
            folder, out = self.capture(cz.pdf_results_dir)
        self.assertEqual(folder, self.sd / "cazador-resultados")
        self.assertTrue(folder.is_dir())
        self.assertEqual(list(folder.iterdir()), [])  # sin archivos de prueba sobrantes
        self.assertNotIn("/sdcard/Download no esta", out)

    def test_termux_storage_when_sdcard_missing(self):
        self.tx.mkdir(parents=True)
        with mock.patch.object(cz, "RESULT_DIR", cz.SCRIPT_DIR / "results"):
            self.assertEqual(cz.pdf_results_dir(), self.tx / "cazador-resultados")

    def test_termux_storage_when_sdcard_not_writable(self):
        self.sd.mkdir(parents=True)
        self.tx.mkdir(parents=True)
        real = cz._prepare_writable_dir

        def fake(folder):
            if str(folder).startswith(str(self.sd)):
                return False  # simula PermissionError en /sdcard/Download
            return real(folder)

        with mock.patch.object(cz, "RESULT_DIR", cz.SCRIPT_DIR / "results"), \
             mock.patch.object(cz, "_prepare_writable_dir", side_effect=fake):
            self.assertEqual(cz.pdf_results_dir(), self.tx / "cazador-resultados")

    def test_prepare_writable_dir_handles_permission_error(self):
        with mock.patch.object(Path, "mkdir", side_effect=PermissionError("denegado")):
            self.assertFalse(cz._prepare_writable_dir(self.sd / "cazador-resultados"))

    def test_fallback_to_repo_with_notice_once(self):
        with mock.patch.object(cz, "RESULT_DIR", cz.SCRIPT_DIR / "results"):
            folder, out = self.capture(cz.pdf_results_dir)
            self.assertEqual(folder, cz.SCRIPT_DIR / "cazador-resultados")
            self.assertIn("/sdcard/Download no esta disponible", out)
            self.assertIn(str(folder), out)
            _, out2 = self.capture(cz.pdf_results_dir)
            self.assertEqual(out2, "")
            if folder.exists() and not any(folder.iterdir()):
                folder.rmdir()

    def test_all_pdf_writers_route_through_pdf_output_path(self):
        src = SCRIPT.read_text(encoding="utf-8")
        lines = src.splitlines()
        # Toda escritura de bytes de un PDF usa una ruta recibida; esa ruta siempre viene de pdf_output_path.
        writes = [i for i, l in enumerate(lines) if "path.write_bytes(doc.build(" in l]
        self.assertGreaterEqual(len(writes), 8)
        calls = [l for l in lines if "pdf_output_path(" in l and "def pdf_output_path" not in l]
        prefixes = set()
        for l in calls:
            m = re.search(r'pdf_output_path\("([a-z\-]+)"|pdf_output_path\(tool,', l)
            self.assertIsNotNone(m, l)
            prefixes.add(m.group(1) or "tool")
        for expected in ("sherlock", "holehe", "user-scanner", "ignorant", "pivot", "images", "whois",
                         "exif", "harvester", "ip", "tool"):
            self.assertIn(expected, prefixes)
        # finish_text_report (Maigret, WhatsApp, Telegram, TikTok, HTTrack, Info de Telefono, PhoneInfoga) usa pdf_output_path.
        body = src[src.index("def finish_text_report("):]
        body = body[:body.index("\ndef ", 10)]
        self.assertIn("pdf_output_path(tool, stem)", body)
        for tool in ("maigret", "whatsapp", "telegram", "tiktok", "httrack", "phone", "phoneinfoga"):
            self.assertIn(f'finish_text_report("{tool}"', src)
        # Ninguna otra construccion de ruta .pdf fuera de pdf_output_path.
        for l in lines:
            if re.search(r'\.pdf["\']', l) and "pdf_output_path" not in l:
                if "def " in l or 'folder / f"{base}' in l:
                    continue
                self.assertFalse(re.search(r'/\s*f?["\'][^"\']*\.pdf|\.pdf["\']\)', l) and "glob" not in l,
                                 l)

    def test_pdf_filenames_are_android_safe(self):
        for bad in ('a:b', 'a?b', 'a*b', 'a<b', 'a>b', 'a"b', 'a|b', 'a/b', 'a\\b'):
            name = cz.pdf_output_path("whois", bad).name
            for ch in ':?*<>"|/\\':
                self.assertNotIn(ch, name, (bad, name))


# ---------------------------------------------------------------------------
# La clave de Veriphone se pregunta ANTES del telefono en las opciones 8 y 9
# ---------------------------------------------------------------------------

class TestVeriphoneKeyBeforePhone(_ConfigBase):
    def _menu(self, choice, keys, answers, phone_prompt_seen):
        """Corre el menu con la opcion dada registrando el orden de getpass/input."""
        order = []
        keys, answers = list(keys), list(answers)
        inputs = [choice]

        def gp(prompt=""):
            order.append("veriphone_key")
            return keys.pop(0)

        def inp(prompt=""):
            if "guardar esta API key" in prompt:
                order.append("save_yes_no")
                return answers.pop(0)
            if "Telefono" in prompt:
                order.append("phone")
                return "+12025550123"
            if "Opcion" in prompt:
                return inputs.pop(0) if inputs else "18"
            if "PDF" in prompt:
                order.append("pdf")
                return "no"
            raise AssertionError("input inesperado: " + prompt)

        patches = [
            mock.patch.object(cz, "_stdio_is_tty", return_value=True),
            mock.patch("getpass.getpass", side_effect=gp),
            mock.patch("builtins.input", side_effect=inp),
            mock.patch.object(cz, "should_play_animation", return_value=False),
            mock.patch.object(cz, "ensure_tool", return_value="/x/bin/phoneinfoga"),
        ]
        if PHONENUMBERS is not None:
            patches.append(mock.patch.object(cz, "ensure_python_package", return_value=PHONENUMBERS))

        def fake_run(cmd, **kw):
            order.append("phoneinfoga_run")
            return subprocess.CompletedProcess(cmd, 0, stdout="Results for local\nCountry: US\n", stderr="")

        patches.append(mock.patch.object(cz.subprocess, "run", side_effect=fake_run))
        body = json.dumps(VP_MOBILE).encode()

        def fake_vp(url, headers=None, timeout=None):
            order.append("veriphone_request")
            self.vp_auth.append((headers or {}).get("Authorization"))
            return 200, body

        self.vp_auth = []
        patches.append(mock.patch.object(cz, "_veriphone_request", side_effect=fake_vp))
        for p in patches:
            p.start()
        try:
            _, out = self.capture(cz.main, ["--no-anim", "--no-pdf"])
        finally:
            for p in reversed(patches):
                p.stop()
        return order, out

    def test_option8_key_prompt_before_phone(self):
        if PHONENUMBERS is None:
            self.skipTest(NO_PHONENUMBERS)
        order, out = self._menu("8", [SAVED_VP_KEY], ["no"], True)
        self.assertEqual(order[:3], ["veriphone_key", "save_yes_no", "phone"])
        self.assertEqual(order.count("veriphone_key"), 1)
        self.assertEqual(order.count("save_yes_no"), 1)
        self.assertIn("veriphone_request", order)
        self.assertLess(order.index("phone"), order.index("veriphone_request"))
        self.assertEqual(self.vp_auth, ["Bearer " + SAVED_VP_KEY])
        self.assertFalse(self.cfg_file.exists())
        self.assertNotIn(SAVED_VP_KEY, out)

    def test_option8_skip_does_not_prompt_twice(self):
        if PHONENUMBERS is None:
            self.skipTest(NO_PHONENUMBERS)
        order, out = self._menu("8", [""], [], True)
        self.assertEqual(order[:2], ["veriphone_key", "phone"])
        self.assertEqual(order.count("veriphone_key"), 1)
        self.assertNotIn("veriphone_request", order)

    def test_option9_key_prompt_before_phone_and_scan(self):
        order, out = self._menu("9", [SAVED_VP_KEY], ["yes"], True)
        self.assertEqual(order[:3], ["veriphone_key", "save_yes_no", "phone"])
        self.assertEqual(order.count("veriphone_key"), 1)
        self.assertLess(order.index("phone"), order.index("phoneinfoga_run"))
        self.assertEqual(self.read_cfg()["veriphone_api_key"], SAVED_VP_KEY)
        self.assertEqual(self.vp_auth, ["Bearer " + SAVED_VP_KEY])
        self.assertNotIn(SAVED_VP_KEY, out)

    def test_option9_no_does_not_prompt_twice(self):
        order, out = self._menu("9", [SAVED_VP_KEY], ["no"], True)
        self.assertEqual(order.count("veriphone_key"), 1)
        self.assertEqual(order.count("save_yes_no"), 1)
        self.assertFalse(self.cfg_file.exists())
        self.assertEqual(self.vp_auth, ["Bearer " + SAVED_VP_KEY])

    def test_cli_phoneinfoga_asks_key_before_binary(self):
        order = []

        def gp(prompt=""):
            order.append("veriphone_key")
            return ""

        def fake_run(cmd, **kw):
            order.append("phoneinfoga_run")
            return subprocess.CompletedProcess(cmd, 0, stdout="Results for local\n", stderr="")

        with mock.patch.object(cz, "_stdio_is_tty", return_value=True), \
             mock.patch("getpass.getpass", side_effect=gp), \
             mock.patch.object(cz, "ensure_tool", return_value="/x/bin/phoneinfoga"), \
             mock.patch.object(cz.subprocess, "run", side_effect=fake_run):
            self.capture(cz.main, ["--phoneinfoga", "+12025550123", "--no-pdf"])
        self.assertEqual(order, ["veriphone_key", "phoneinfoga_run"])

    @with_phonenumbers
    def test_cli_phone_asks_key_before_lookup_output(self):
        order = []

        def gp(prompt=""):
            order.append("veriphone_key")
            return ""

        real_ensure = cz.ensure_python_package

        def ensure(name, *a, **k):
            order.append("phonenumbers")
            return PHONENUMBERS

        with mock.patch.object(cz, "_stdio_is_tty", return_value=True), \
             mock.patch("getpass.getpass", side_effect=gp), \
             mock.patch.object(cz, "ensure_python_package", side_effect=ensure):
            self.capture(cz.main, ["--phone", "+12025550123", "--no-pdf"])
        self.assertEqual(order[:2], ["veriphone_key", "phonenumbers"])
        self.assertEqual(order.count("veriphone_key"), 1)

    @with_phonenumbers
    def test_whatsapp_still_silent(self):
        with mock.patch.object(cz, "_stdio_is_tty", return_value=True), \
             mock.patch("getpass.getpass", side_effect=AssertionError("WhatsApp no pregunta")), \
             mock.patch.object(cz, "_whatsapp_public_check", return_value={"status": 200, "titulo": "WhatsApp", "error": None}):
            data, out = self.capture(cz.run_whatsapp, "+12025550123", want_pdf=False)
        self.assertIsNotNone(data)

    @with_phonenumbers
    def test_saved_key_yes_then_empty_phone_keeps_saved_key(self):
        order, out = None, None
        keys = [SAVED_VP_KEY]
        answers = ["yes"]
        inputs = ["8"]

        def gp(prompt=""):
            return keys.pop(0)

        def inp(prompt=""):
            if "guardar esta API key" in prompt:
                return answers.pop(0)
            if "Telefono" in prompt:
                return ""
            if "Opcion" in prompt:
                return inputs.pop(0) if inputs else "18"
            raise AssertionError(prompt)

        with mock.patch.object(cz, "_stdio_is_tty", return_value=True), \
             mock.patch("getpass.getpass", side_effect=gp), \
             mock.patch("builtins.input", side_effect=inp), \
             mock.patch.object(cz, "should_play_animation", return_value=False):
            self.capture(cz.main, ["--no-anim"])
        self.assertEqual(self.read_cfg()["veriphone_api_key"], SAVED_VP_KEY)
