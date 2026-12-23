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
        self._saved_auto = cz.AUTO_INSTALL
        cz.AUTO_INSTALL = True
        cz._INSTALL_FAILED.clear()

    def tearDown(self):
        cz.AUTO_INSTALL = self._saved_auto
        cz._INSTALL_FAILED.clear()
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
        p = run_cli(stdin="99\n10\n")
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
        with mock.patch("builtins.input", side_effect=["8", "+12025550123", "10"]):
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
             mock.patch.object(cz, "find_tool", return_value=None), \
             mock.patch.object(cz.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0)):
            ok, out = self.capture(cz.username_search, "sherlock", "usuario")
        self.assertFalse(ok)
        self.assertIn("No se pudo instalar", out)
        self.assertNotIn("[OK]", out)

    def test_installer_oserror_no_crash(self):
        with mock.patch.object(cz, "AUTO_INSTALL", True), \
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

        with mock.patch.object(cz, "AUTO_INSTALL", True), \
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
        self.assertIn("Opcion (1-10)", p.stdout)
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
        with mock.patch.object(cz, "phoneinfoga_asset_name", return_value="phoneinfoga_Linux_x86_64.tar.gz"), \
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
        self.assertEqual(cz.normalize_phone_arg("2025550123"), "2025550123")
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
        self.assertEqual(labels["10"], "Salir")

    def test_option_9_runs_phoneinfoga(self):
        with mock.patch.object(cz, "run_phoneinfoga") as rp, \
             mock.patch("builtins.input", side_effect=["9", "+12025550123", "10"]):
            code, out = self.capture(cz.main, [])
        self.assertEqual(code, 0)
        rp.assert_called_once_with()
        self.assertIn("10. Salir", out)

    def test_old_exit_9_is_not_exit(self):
        with mock.patch.object(cz, "run_phoneinfoga"), \
             mock.patch("builtins.input", side_effect=["9", "+12025550123", "99", "10"]):
            code, out = self.capture(cz.main, [])
        self.assertEqual(code, 0)
        self.assertIn("1 al 10", out)


if __name__ == "__main__":
    unittest.main()
