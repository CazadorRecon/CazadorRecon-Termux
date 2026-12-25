#!/usr/bin/env python3
"""
CazadorRecon v21.0 - Kit OSINT para Termux y Linux
Sherlock, Maigret, Holehe, WhatsApp, Telegram, TikTok, HTTrack, Info de Telefono, PhoneInfoga,
User Scanner, Ignorant, Pivote Correo -> Usuario,
Imagen de Perfil + Busqueda Inversa,
WHOIS, ExifTool, theHarvester, IP Geolocation
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

VERSION = "21.0"

SCRIPT_DIR = Path(__file__).resolve().parent
# Puede sobreescribirse con la variable de entorno CAZADOR_RESULTS_DIR (util para pruebas).
RESULT_DIR = Path(os.environ.get("CAZADOR_RESULTS_DIR") or (SCRIPT_DIR / "results"))

RESULT_FOLDERS = [
    "sherlock", "maigret", "holehe", "whatsapp", "telegram",
    "tiktok", "websites", "phone", "phoneinfoga",
    "user_scanner", "ignorant", "pivot", "images",
    "whois", "exif", "harvester", "ip",
]

# Binarios descargados por CazadorRecon (p. ej. PhoneInfoga).
LOCAL_BIN_DIR = SCRIPT_DIR / "bin"

PROXIES_FILE = SCRIPT_DIR / "proxies.txt"

HTTP_USER_AGENT = "Mozilla/5.0 (compatible; CazadorRecon/" + VERSION + ")"


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def ensure_results_dir(subfolder):
    """Crea results/<subfolder> bajo demanda y devuelve la ruta."""
    path = RESULT_DIR / subfolder
    path.mkdir(parents=True, exist_ok=True)
    return path


def sanitize_filename(value, default="resultado", max_len=80):
    """Convierte un texto en un nombre de archivo seguro (sin rutas ni separadores)."""
    value = (value or "").strip()
    value = re.sub(r"[^A-Za-z0-9._@+-]+", "_", value)
    value = value.strip("._")
    if not value or value in {".", ".."}:
        value = default
    return value[:max_len]


def timestamp():
    return datetime.now().strftime("%Y%m%d_%H%M%S")


# Todos los reportes PDF de todas las herramientas se guardan juntos en una carpeta cazador-resultados/
# (los .txt/.json/.xml siguen en results/<herramienta>/). Orden de busqueda: ver pdf_results_dir().
PDF_DIR_NAME = "cazador-resultados"
SDCARD_DOWNLOAD_DIR = Path("/sdcard/Download")          # Android (Kali NetHunter / Termux con acceso a /sdcard)
TERMUX_DOWNLOAD_DIR = Path.home() / "storage" / "downloads"  # Termux normal (termux-setup-storage)
_PDF_FALLBACK_NOTIFIED = False


def _prepare_writable_dir(folder):
    """Crea la carpeta si falta y comprueba que se puede escribir en ella. Devuelve True si sirve."""
    import tempfile

    try:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        if not folder.is_dir():
            return False
        fd, probe = tempfile.mkstemp(prefix=".cazador-write-", dir=str(folder))
        os.close(fd)
        try:
            os.unlink(probe)
        except OSError:
            pass
        return True
    except (OSError, ValueError):
        return False


def pdf_results_dir():
    """
    Carpeta unica donde se guardan TODOS los PDF. Orden:
    1. $CAZADOR_PDF_DIR si esta definida.
    2. <carpeta padre de CAZADOR_RESULTS_DIR>/cazador-resultados si CAZADOR_RESULTS_DIR esta definida.
    3. /sdcard/Download/cazador-resultados si /sdcard/Download existe y se puede escribir.
    4. ~/storage/downloads/cazador-resultados si existe y se puede escribir (Termux).
    5. <carpeta padre de RESULT_DIR>/cazador-resultados (junto al programa) como respaldo.
    """
    global _PDF_FALLBACK_NOTIFIED
    override = os.environ.get("CAZADOR_PDF_DIR", "").strip()
    if override:
        folder = Path(override).expanduser()
        folder.mkdir(parents=True, exist_ok=True)
        return folder
    if os.environ.get("CAZADOR_RESULTS_DIR", "").strip():
        folder = Path(RESULT_DIR).parent / PDF_DIR_NAME
        folder.mkdir(parents=True, exist_ok=True)
        return folder
    for base in (SDCARD_DOWNLOAD_DIR, TERMUX_DOWNLOAD_DIR):
        try:
            available = Path(base).is_dir()
        except OSError:
            available = False
        if available:
            candidate = Path(base) / PDF_DIR_NAME
            if _prepare_writable_dir(candidate):
                return candidate
    folder = Path(RESULT_DIR).parent / PDF_DIR_NAME
    folder.mkdir(parents=True, exist_ok=True)
    if not _PDF_FALLBACK_NOTIFIED:
        _PDF_FALLBACK_NOTIFIED = True
        print(f"[i] /sdcard/Download no esta disponible o no se puede escribir; los PDF se guardan en: {folder}")
    return folder


def pdf_output_path(tool_name, stem):
    """Ruta nueva y sin colisiones: cazador-resultados/<herramienta>_<nombre>_<fecha>.pdf."""
    folder = pdf_results_dir()
    clean_stem = re.sub(r"_\d{8}_\d{6}$", "", str(stem)) or str(stem)
    base = f"{sanitize_filename(tool_name, 'cazador', 30)}_{sanitize_filename(clean_stem, 'reporte', 80)}_{timestamp()}"
    path = folder / f"{base}.pdf"
    n = 2
    while path.exists():
        path = folder / f"{base}_{n}.pdf"
        n += 1
    return path


# Pregunta "Quieres PDF?" (se fuerza con --pdf / --no-pdf).
PDF_CHOICE = None  # None = preguntar si hay terminal; True/False = forzado por --pdf/--no-pdf
PDF_PROMPT = "Quieres generar PDF de los resultados? (yes/no): "
_PDF_YES = {"yes", "y", "si", "sí", "s"}
_PDF_NO = {"no", "n"}


def _stdin_is_tty():
    try:
        return bool(sys.stdin.isatty())
    except (AttributeError, ValueError, OSError):
        return False


def ask_want_pdf(want_pdf=None, default_non_tty=True):
    """
    Decide si se genera el PDF.
    - want_pdf explicito (True/False) manda.
    - --pdf / --no-pdf fuerzan la respuesta sin preguntar.
    - Si la entrada es una terminal, pregunta 'Quieres generar PDF de los resultados? (yes/no): '.
      Acepta yes/y/si/si con tilde/s y no/n (sin distinguir mayusculas). Reintenta hasta 3 veces;
      si no hay respuesta valida, o EOF/Ctrl+C, usa False.
    - Sin terminal (scripts, tuberias) conserva el comportamiento anterior: genera el PDF.
    """
    if want_pdf is not None:
        return bool(want_pdf)
    if PDF_CHOICE is not None:
        return PDF_CHOICE
    if not _stdin_is_tty():
        return default_non_tty
    for _ in range(3):
        try:
            ans = input(PDF_PROMPT).strip().lower()
        except EOFError:
            print()
            return False
        except KeyboardInterrupt:
            print("\n[i] PDF omitido.")
            return False
        if ans in _PDF_YES:
            return True
        if ans in _PDF_NO:
            return False
        print("[!] Responde yes o no.")
    return False


def pdf_skipped_note(txt_path=None):
    msg = "[i] PDF omitido (respondiste no)."
    if txt_path:
        msg += f" Los resultados completos estan arriba y en: {txt_path}"
    else:
        msg += " Los resultados completos se muestran en pantalla."
    print(msg)


def write_text_pdf(path, title, subtitle, text):
    """PDF 1.4 sencillo (sin dependencias) con un texto de resultados linea por linea."""
    path = Path(path)
    dark = (0.10, 0.14, 0.20)
    doc = _PdfDoc()
    y, header_next = _report_pdf_header(doc, f"CazadorRecon v{VERSION} - {title}", subtitle,
                                        [f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"], [], None)
    lay = _ReportLayout(doc, header_next)
    for line in strip_ansi(text or "").splitlines():
        if not line.strip():
            y -= 6
            continue
        stripped = line.strip()
        url = safe_http_url(stripped)
        if url:
            y = lay.link_line(y, "", url, size=8)
        else:
            y = lay.paragraph(y, line.rstrip(), size=8, color=(0.1, 0.1, 0.1))
    _report_pdf_footer(doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(doc.build(title=f"CazadorRecon v{VERSION} - {title} - {subtitle}"))
    return path


def finish_text_report(tool, stem, title, subtitle, text, want_pdf=None, open_pdf=True, txt_path=None):
    """Para herramientas sin PDF propio: si el usuario quiere PDF, lo crea en cazador-resultados/."""
    if not ask_want_pdf(want_pdf):
        pdf_skipped_note(txt_path)
        return None
    try:
        pdf_path = pdf_output_path(tool, stem)
        write_text_pdf(pdf_path, title, subtitle, text)
    except Exception as e:
        print(f"[!] No se pudo generar el PDF de {title}: {e}")
        return None
    print(f"[+] PDF guardado en: {pdf_path}")
    _pdf_open_after(pdf_path, open_pdf)
    return pdf_path


def save_text(subfolder, filename, content):
    """Guarda texto en results/<subfolder>/<filename> y devuelve la ruta."""
    folder = ensure_results_dir(subfolder)
    path = folder / filename
    path.write_text(content, encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# Proxies / Tor (opcionales, no usados por el menu actualmente)
# ---------------------------------------------------------------------------

def load_proxies(path=PROXIES_FILE):
    """Lee proxies desde proxies.txt junto al script. Devuelve [] si no existe."""
    path = Path(path)
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            return [line.strip() for line in f if line.strip() and not line.startswith("#")]
    return []


def get_session(proxy=None, use_tor=False):
    """Crea una sesion requests opcionalmente con proxy o Tor (requiere requests[socks])."""
    import requests  # import perezoso: el menu no depende de requests

    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0"})
    if use_tor:
        session.proxies = {"http": "socks5h://127.0.0.1:9050", "https": "socks5h://127.0.0.1:9050"}
    elif proxy:
        session.proxies = {"http": proxy, "https": proxy}
    return session


# ---------------------------------------------------------------------------
# Herramientas externas
# ---------------------------------------------------------------------------

TOOLS = {
    "sherlock": "pip install sherlock-project",
    "maigret": "pip install maigret",
    "holehe": "pip install holehe",
    "httrack": "Termux: pkg install httrack | Debian/Ubuntu: sudo apt install httrack | macOS: brew install httrack",
}

# Paquetes pip que proveen cada ejecutable.
PIP_PACKAGES = {
    "sherlock": "sherlock-project",
    "maigret": "maigret",
    "holehe": "holehe",
}

# Instalacion automatica bajo demanda (se desactiva con --no-auto-install).
AUTO_INSTALL = True
# Herramientas cuya instalacion automatica ya fallo en esta ejecucion (no reintentar).
_INSTALL_FAILED = set()


def find_tool(binary):
    """
    Busca un ejecutable y devuelve su ruta, o None.
    Revisa PATH y tambien el directorio del interprete actual, para encontrar
    herramientas instaladas en un venv aunque no este activado
    (p. ej. .venv/bin/python cazadorrecon.py).
    """
    candidates = [binary]
    if os.name == "nt" and not binary.lower().endswith((".exe", ".bat", ".cmd")):
        candidates += [binary + ".exe", binary + ".bat", binary + ".cmd"]
    for name in candidates:
        found = shutil.which(name)
        if found:
            return found
    exe_dir = Path(sys.executable).parent
    folders = [exe_dir, exe_dir / "Scripts", PROJECT_VENV / "bin", PROJECT_VENV / "Scripts",
               LOCAL_BIN_DIR]
    folders += _user_bin_dirs()
    for folder in folders:
        for name in candidates:
            candidate = folder / name
            if candidate.is_file() and (os.name == "nt" or os.access(candidate, os.X_OK)):
                return str(candidate)
    return None


# Compatibilidad con el nombre anterior.
find_binary = find_tool


# ---------------------------------------------------------------------------
# Entorno de Python para instalar dependencias
# ---------------------------------------------------------------------------

PROJECT_VENV = SCRIPT_DIR / ".venv"
_VENV_FAILED = False
# True si se usa 'pip install --user' con el pip del sistema (respaldo sin venv).
_PIP_USER_FALLBACK = False


def _venv_python(venv_dir):
    venv_dir = Path(venv_dir)
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def _user_base():
    import site
    base = getattr(site, "USER_BASE", None)
    if base:
        return Path(base)
    return Path.home() / ".local"


def _user_bin_dirs():
    """Carpetas donde pip deja ejecutables instalados con --user (~/.local/bin en Linux)."""
    try:
        base = _user_base()
    except Exception:
        base = Path.home() / ".local"
    dirs = [base / "bin", base / "Scripts"]
    if os.name == "nt":
        dirs.append(base / f"Python{sys.version_info.major}{sys.version_info.minor}" / "Scripts")
    home_local = Path.home() / ".local" / "bin"
    if home_local not in dirs:
        dirs.append(home_local)
    return dirs


def _user_site_packages():
    import site
    try:
        return Path(site.getusersitepackages())
    except Exception:
        return None


def add_user_site_to_path():
    """Permite importar paquetes instalados con 'pip install --user'."""
    d = _user_site_packages()
    if d is not None and d.is_dir() and str(d) not in sys.path:
        sys.path.append(str(d))


def _project_site_packages():
    dirs = []
    lib = PROJECT_VENV / "lib"
    if lib.is_dir():
        dirs += sorted(lib.glob("python*/site-packages"))
    win = PROJECT_VENV / "Lib" / "site-packages"
    if win.is_dir():
        dirs.append(win)
    return dirs


def add_project_venv_to_path():
    """Permite importar paquetes instalados en ./.venv aunque se ejecute con el Python del sistema."""
    for d in _project_site_packages():
        if str(d) not in sys.path:
            sys.path.append(str(d))
    if _PIP_USER_FALLBACK:
        add_user_site_to_path()


def _in_venv():
    return sys.prefix != getattr(sys, "base_prefix", sys.prefix)


def _pip_usable(python):
    """Comprueba si un interprete tiene pip, sin lanzar procesos."""
    python = Path(python)
    # Sin resolve(): .venv/bin/python es un enlace al Python del sistema.
    same = os.path.abspath(python) == os.path.abspath(sys.executable)
    if same:
        import importlib.util
        try:
            return importlib.util.find_spec("pip") is not None
        except (ImportError, ValueError):
            return False
    if not python.exists():
        return False
    root = python.parent.parent
    if (root / "Lib" / "site-packages" / "pip").is_dir():
        return True
    lib = root / "lib"
    return lib.is_dir() and any(lib.glob("python*/site-packages/pip"))


def _externally_managed():
    """True si el Python del sistema bloquea 'pip install' (PEP 668, p. ej. Debian/Ubuntu/Kali)."""
    if _in_venv():
        return False
    import sysconfig
    for key in ("stdlib", "platstdlib"):
        path = sysconfig.get_path(key)
        if path and (Path(path) / "EXTERNALLY-MANAGED").exists():
            return True
    return False


def venv_package_name():
    """Paquete Debian/Ubuntu/Kali con ensurepip para ESTA version de Python (p. ej. python3.13-venv)."""
    return f"python{sys.version_info.major}.{sys.version_info.minor}-venv"


def _project_venv_ready():
    vpy = _venv_python(PROJECT_VENV)
    return vpy.exists() and _pip_usable(vpy)


def _remove_broken_project_venv():
    """Borra un ./.venv a medias (p. ej. creado sin ensurepip) para no confundirlo con uno funcional."""
    if PROJECT_VENV.exists() and not _project_venv_ready():
        shutil.rmtree(PROJECT_VENV, ignore_errors=True)


def _try_create_venv():
    try:
        rc = subprocess.run([sys.executable, "-m", "venv", str(PROJECT_VENV)], check=False).returncode
    except OSError:
        rc = -1
    return rc == 0 and _project_venv_ready()


def _try_create_virtualenv():
    """Respaldo: crea ./.venv con el ejecutable 'virtualenv' si esta instalado."""
    exe = shutil.which("virtualenv")
    if not exe:
        return False
    print("[*] 'python -m venv' no funciono; intentando crear el entorno con virtualenv...", flush=True)
    _remove_broken_project_venv()
    try:
        rc = subprocess.run([exe, "-p", sys.executable, str(PROJECT_VENV)], check=False).returncode
    except OSError:
        rc = -1
    return rc == 0 and _project_venv_ready()


def _print_venv_help():
    pkg = venv_package_name()
    if is_termux():
        print("[!] No se pudo preparar un entorno para instalar dependencias. En Termux: pkg install python")
        return
    print(f"[!] No se pudo crear el entorno .venv. En Debian/Ubuntu/Kali instala: sudo apt install {pkg}")
    print("[i] o: sudo apt install python3-pip  (asi se puede usar 'pip install --user' como alternativa)")
    print("[i] otra opcion: sudo apt install virtualenv  (o pipx/pip install virtualenv)")


def get_pip_python():
    """
    Devuelve la ruta del interprete cuyo pip se usara para instalar dependencias.
    - Si el Python actual tiene pip y puede instalar (venv, Termux, etc.), se usa ese.
    - Si no (sin pip, o Python del sistema 'externally managed'), se usa/crea
      el entorno ./.venv junto al script.
    - Si 'python -m venv' falla (p. ej. falta ensurepip / python3.X-venv en Kali):
        1) se intenta crear ./.venv con 'virtualenv' si existe;
        2) si el Python del sistema tiene pip, se usa 'pip install --user'
           (con --break-system-packages si aplica PEP 668).
    - Si nada funciona, borra el ./.venv a medias y devuelve None (sin reintentar
      en la misma ejecucion).
    """
    global _VENV_FAILED, _PIP_USER_FALLBACK
    if _pip_usable(sys.executable) and not _externally_managed():
        return sys.executable

    if _project_venv_ready():
        add_project_venv_to_path()
        return str(_venv_python(PROJECT_VENV))

    if _PIP_USER_FALLBACK:
        return sys.executable
    if _VENV_FAILED:
        return None

    print(f"[*] Preparando entorno local en {PROJECT_VENV} ...", flush=True)
    if _try_create_venv() or _try_create_virtualenv():
        add_project_venv_to_path()
        return str(_venv_python(PROJECT_VENV))

    _remove_broken_project_venv()

    if _pip_usable(sys.executable):
        _PIP_USER_FALLBACK = True
        print("[*] No se pudo crear .venv; se usara el pip del sistema con --user "
              f"(paquetes en {_user_base()}).", flush=True)
        add_user_site_to_path()
        return sys.executable

    _VENV_FAILED = True
    _print_venv_help()
    return None


def pip_install(package):
    """Instala un paquete pip en el entorno adecuado. Devuelve el codigo de salida."""
    python = get_pip_python()
    if python is None:
        return -1
    cmd = [python, "-m", "pip", "install"]
    if _PIP_USER_FALLBACK and os.path.abspath(python) == os.path.abspath(sys.executable):
        cmd.append("--user")
        if _externally_managed():
            cmd.append("--break-system-packages")
    cmd.append(package)
    rc = _run_install(cmd)
    add_project_venv_to_path()
    return rc


def _run_install(cmd):
    """Ejecuta un comando de instalacion SIN shell. Devuelve el codigo de salida."""
    print(f"[*] Ejecutando: {' '.join(cmd)}", flush=True)
    try:
        return subprocess.run(cmd, check=False).returncode
    except OSError as e:
        print(f"[!] No se pudo ejecutar el instalador: {e}")
        return -1


def is_termux():
    return "com.termux" in os.environ.get("PREFIX", "") or Path("/data/data/com.termux").exists()


def httrack_install_command():
    """Devuelve el comando para instalar httrack segun el sistema, o None si no hay gestor."""
    if is_termux() and shutil.which("pkg"):
        return ["pkg", "install", "-y", "httrack"]
    if sys.platform == "darwin" and shutil.which("brew"):
        return ["brew", "install", "httrack"]
    apt = shutil.which("apt-get")
    if apt:
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            return [apt, "install", "-y", "httrack"]
        sudo = shutil.which("sudo")
        if sudo:
            # -n: no pedir contrasena de forma interactiva; falla limpio si hace falta.
            return [sudo, "-n", apt, "install", "-y", "httrack"]
        return None
    if shutil.which("pkg"):
        return ["pkg", "install", "-y", "httrack"]
    if shutil.which("brew"):
        return ["brew", "install", "httrack"]
    return None


def _install_failed(name, manual=None):
    _INSTALL_FAILED.add(name)
    print(f"[!] No se pudo instalar '{name}' automaticamente.")
    print(f"[i] Instalalo manualmente con: {manual or TOOLS.get(name, 'consulta la documentacion de ' + name)}")
    return None


# ---------------------------------------------------------------------------
# PhoneInfoga (binario Go de GitHub releases)
# ---------------------------------------------------------------------------

PHONEINFOGA_RELEASES = "https://github.com/sundowndev/phoneinfoga/releases"
PHONEINFOGA_DOWNLOAD = PHONEINFOGA_RELEASES + "/latest/download/"
PHONEINFOGA_CHECKSUMS = "phoneinfoga_checksums.txt"
TOOLS_PHONEINFOGA_MANUAL = (
    f"descarga el archivo de tu sistema desde {PHONEINFOGA_RELEASES} "
    "y coloca el binario 'phoneinfoga' en la carpeta bin/ junto a cazadorrecon.py"
)
TOOLS["phoneinfoga"] = TOOLS_PHONEINFOGA_MANUAL

_PI_OS = {"linux": "Linux", "darwin": "Darwin", "windows": "Windows"}
_PI_ARCH = {
    "x86_64": "x86_64", "amd64": "x86_64",
    "aarch64": "arm64", "arm64": "arm64",
    "armv7l": "armv7", "armv7": "armv7",
    "armv6l": "armv6", "armv6": "armv6",
    "i386": "i386", "i686": "i386", "x86": "i386",
}


def phoneinfoga_asset_name(system=None, machine=None):
    """Nombre del .tar.gz de PhoneInfoga para este sistema, o None si no hay version."""
    import platform

    system = (system if system is not None else platform.system()).lower()
    machine = (machine if machine is not None else platform.machine()).lower()
    os_name = _PI_OS.get(system)
    arch = _PI_ARCH.get(machine)
    if not os_name or not arch:
        return None
    if os_name == "Darwin" and arch not in ("x86_64", "arm64"):
        return None
    return f"phoneinfoga_{os_name}_{arch}.tar.gz"


def _download_bytes(url, timeout=60, max_bytes=200 * 1024 * 1024):
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": "CazadorRecon/" + VERSION})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("descarga demasiado grande")
    return data


def _expected_sha256(checksums_text, asset):
    for line in checksums_text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == asset:
            digest = parts[0].lower()
            if re.fullmatch(r"[0-9a-f]{64}", digest):
                return digest
    return None


def _extract_phoneinfoga(archive_bytes, dest):
    """Extrae SOLO el binario 'phoneinfoga' del tar.gz hacia dest (sin rutas)."""
    import io
    import tarfile

    wanted = {"phoneinfoga", "phoneinfoga.exe"}
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as tar:
        member = None
        for m in tar.getmembers():
            base = m.name.replace("\\", "/").split("/")[-1]
            if m.isfile() and base in wanted and ".." not in m.name.replace("\\", "/").split("/"):
                member = m
                break
        if member is None:
            raise ValueError("el archivo no contiene el binario phoneinfoga")
        src = tar.extractfile(member)
        if src is None:
            raise ValueError("no se pudo leer el binario")
        data = src.read()
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    tmp.write_bytes(data)
    tmp.chmod(0o755)
    tmp.replace(dest)
    return dest


def _binary_runs(path):
    """True si el binario se puede ejecutar en este sistema."""
    try:
        r = subprocess.run([str(path), "version"], check=False, capture_output=True, timeout=30)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def install_phoneinfoga():
    """Descarga PhoneInfoga desde GitHub, verifica SHA256 y lo guarda en bin/. Devuelve la ruta o None."""
    import hashlib

    manual = TOOLS["phoneinfoga"]
    asset = phoneinfoga_asset_name()
    if asset is None:
        import platform
        print(f"[!] No hay binario de PhoneInfoga para este sistema ({platform.system()} {platform.machine()}).")
        return _install_failed("phoneinfoga", manual)

    try:
        print(f"[*] Descargando {asset} desde GitHub...", flush=True)
        archive = _download_bytes(PHONEINFOGA_DOWNLOAD + asset)
        checksums = _download_bytes(PHONEINFOGA_DOWNLOAD + PHONEINFOGA_CHECKSUMS).decode("utf-8", "replace")
    except Exception as e:  # red, DNS, HTTP, timeout
        print(f"[!] Error de descarga: {e}")
        return _install_failed("phoneinfoga", manual)

    expected = _expected_sha256(checksums, asset)
    actual = hashlib.sha256(archive).hexdigest()
    if expected is None:
        print(f"[!] No se encontro el checksum de {asset}; se cancela la instalacion por seguridad.")
        return _install_failed("phoneinfoga", manual)
    if actual != expected:
        print(f"[!] El checksum SHA256 de {asset} no coincide; se descarta la descarga.")
        return _install_failed("phoneinfoga", manual)
    print("[*] Checksum SHA256 verificado.", flush=True)

    suffix = ".exe" if asset.startswith("phoneinfoga_Windows") else ""
    dest = LOCAL_BIN_DIR / ("phoneinfoga" + suffix)
    try:
        _extract_phoneinfoga(archive, dest)
    except Exception as e:
        print(f"[!] No se pudo extraer PhoneInfoga: {e}")
        return _install_failed("phoneinfoga", manual)

    if not _binary_runs(dest):
        print("[!] PhoneInfoga se descargo pero no se puede ejecutar en este sistema.")
        if is_termux():
            print("[i] En Termux/Android los binarios Linux pueden no funcionar. Alternativa: "
                  "pkg install golang && go install github.com/sundowndev/phoneinfoga/v2@latest")
        try:
            dest.unlink()
        except OSError:
            pass
        return _install_failed("phoneinfoga", manual)
    return str(dest)


def ensure_tool(name):
    """
    Devuelve la ruta del ejecutable. Si falta y la instalacion automatica esta
    activada, intenta instalarlo y vuelve a comprobar. Devuelve None si no esta disponible.
    """
    found = find_tool(name)
    if found:
        return found
    manual = TOOLS.get(name)
    if not AUTO_INSTALL or name in _INSTALL_FAILED:
        print(f"[!] '{name}' no esta instalado o no esta en el PATH.")
        print(f"[i] Instalalo con: {manual or 'consulta la documentacion de ' + name}")
        if not AUTO_INSTALL:
            print("[i] La instalacion automatica esta desactivada (--no-auto-install).")
        return None

    print(f"[*] Instalando dependencias para '{name}'...", flush=True)
    if name == "phoneinfoga":
        installed = install_phoneinfoga()
        if installed:
            print("[OK] 'phoneinfoga' instalado correctamente.")
            return installed
        return None
    if name in PIP_PACKAGES:
        rc = pip_install(PIP_PACKAGES[name])
        found = find_tool(name)
        if found:
            print(f"[OK] '{name}' instalado correctamente.")
            return found
        if rc != 0:
            print(f"[!] El instalador termino con error (codigo {rc}).")
        return _install_failed(name, manual)
    if name == "httrack":
        cmd = httrack_install_command()
        if cmd is None:
            print("[!] No se encontro un gestor de paquetes compatible (pkg, apt-get o brew), "
                  "o faltan permisos de administrador (sudo).")
            return _install_failed(name, manual)
    else:
        return _install_failed(name, manual)

    rc = _run_install(cmd)
    found = find_tool(name)
    if found:
        print(f"[OK] '{name}' instalado correctamente.")
        return found
    if rc != 0:
        print(f"[!] El instalador termino con error (codigo {rc}).")
    return _install_failed(name, manual)


def ensure_python_package(import_name, pip_name=None):
    """
    Importa un paquete de Python; si falta, lo instala con pip (si esta permitido)
    y reintenta el import una vez. Devuelve el modulo o None.
    """
    import importlib

    pip_name = pip_name or import_name
    add_project_venv_to_path()
    try:
        return importlib.import_module(import_name)
    except ImportError:
        pass

    manual = f"{Path(sys.executable).name} -m pip install {pip_name}"
    if not AUTO_INSTALL or import_name in _INSTALL_FAILED:
        print(f"[!] Falta la libreria '{pip_name}'. Instalala con: {manual}")
        return None

    print(f"[*] Instalando dependencias para '{pip_name}'...", flush=True)
    rc = pip_install(pip_name)
    add_project_venv_to_path()
    importlib.invalidate_caches()
    try:
        module = importlib.import_module(import_name)
    except ImportError:
        module = None
    if module is not None:
        print(f"[OK] '{pip_name}' instalado correctamente.")
        return module
    if rc != 0:
        print(f"[!] pip termino con error (codigo {rc}).")
    _install_failed(import_name, manual)
    return None


def run_external(name, args, cwd=None):
    """
    Ejecuta una herramienta externa SIN shell (instalandola antes si falta).
    Devuelve el codigo de salida, o None si la herramienta no esta disponible.
    """
    binary = ensure_tool(name)
    if not binary:
        return None
    cmd = [binary, *args]
    try:
        result = subprocess.run(cmd, check=False, cwd=cwd)
    except OSError as e:
        print(f"[!] No se pudo ejecutar {name}: {e}")
        return -1
    return result.returncode


def report_result(name, returncode, output_path=None):
    """Imprime [OK] solo si el comando termino con codigo 0. Devuelve True si fue exitoso."""
    if returncode is None:
        return False
    if returncode != 0:
        print(f"[!] {name} termino con error (codigo {returncode}).")
        return False
    msg = f"[OK] {name} finalizado correctamente."
    if output_path:
        msg += f" Resultados en: {output_path}"
    print(msg)
    return True


def username_search(tool, username, want_pdf=None):
    """Sherlock / Maigret: busqueda de username, resultados en results/<tool>/."""
    username = (username or "").strip()
    if not username:
        print("[!] El username no puede estar vacio.")
        return False
    out_dir = ensure_results_dir(tool)
    args = [username, "--timeout", "15", "--folderoutput", str(out_dir)]
    if tool == "sherlock":
        # Sherlock 0.16+ no crea el .txt por defecto; --txt lo habilita para generar el PDF.
        args.append("--txt")
    want = ask_want_pdf(want_pdf)
    print(f"\n[+] Ejecutando {tool} para: {username}", flush=True)
    started_at = datetime.now().timestamp()
    captured = None
    if tool == "maigret":
        # Maigret: se captura la salida para poder incluirla en el PDF y se muestra en pantalla.
        binary = ensure_tool("maigret")
        if not binary:
            return False
        try:
            proc = subprocess.run([binary, *args], check=False, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace")
            rc = proc.returncode
            captured = strip_ansi((proc.stdout or "") + (proc.stderr or ""))
        except OSError as e:
            print(f"[!] No se pudo ejecutar maigret: {e}")
            rc, captured = -1, ""
        if captured:
            print(captured, end="" if captured.endswith("\n") else "\n")
    else:
        rc = run_external(tool, args)
    ok = report_result(tool, rc, out_dir)
    if ok and tool == "sherlock":
        if want:
            export_sherlock_pdf(username, out_dir, started_at)
        else:
            txt = find_sherlock_txt(out_dir, username, started_at)
            if txt is not None:
                try:
                    print("\n" + txt.read_text(encoding="utf-8", errors="replace").rstrip())
                except OSError:
                    pass
            pdf_skipped_note(txt)
    elif ok and tool == "maigret":
        finish_text_report("maigret", sanitize_filename(username, "usuario"), "Maigret", username,
                           captured or "", want_pdf=want, txt_path=out_dir)
    return ok


def holehe_lookup(email, open_pdf=True, want_pdf=None):
    """Holehe: comprueba en que sitios esta registrado un email."""
    email = (email or "").strip()
    if not email or "@" not in email:
        print("[!] Ingresa un correo electronico valido.")
        return False
    out_dir = ensure_results_dir("holehe")
    want = ask_want_pdf(want_pdf)
    print(f"\n[+] Ejecutando holehe para: {email}", flush=True)
    # Nota: holehe con -C termina con exit("...") y devuelve codigo 1 aunque tenga exito,
    # por eso no usamos -C; capturamos la salida y la guardamos nosotros.
    binary = ensure_tool("holehe")
    if not binary:
        return False
    try:
        result = subprocess.run([binary, email, "--no-clear", "--no-color"], check=False,
                                cwd=str(out_dir), capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
    except OSError as e:
        print(f"[!] No se pudo ejecutar holehe: {e}")
        return False
    output = (result.stdout or "") + (result.stderr or "")
    if output:
        print(output, end="" if output.endswith("\n") else "\n")
    if result.returncode != 0:
        return report_result("holehe", result.returncode)
    path = out_dir / f"{sanitize_filename(email, 'email')}_{timestamp()}.txt"
    path.write_text(output, encoding="utf-8")
    ok = report_result("holehe", 0, path)
    if want:
        export_holehe_pdf(path, email, open_pdf=open_pdf)
    else:
        pdf_skipped_note(path)
    return ok


def web_downloader(url=None, folder_name=None, want_pdf=None):
    """Descarga un sitio web con HTTrack hacia results/websites/."""
    if url is None:
        url = input("\nIngresa la URL del sitio web: ")
    url = (url or "").strip()
    if not url:
        print("[!] La URL no puede estar vacia.")
        return False
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    if folder_name is None:
        folder_name = input("Nombre de la carpeta para guardar el sitio: ")
    folder_name = (folder_name or "").strip()
    if not folder_name:
        folder_name = "website_" + timestamp()
    folder_name = sanitize_filename(folder_name, default="website_" + timestamp())

    output_path = ensure_results_dir("websites") / folder_name

    print("\n[+] Descargando sitio web con HTTrack...")
    print(f"[+] URL: {url}")
    print(f"[+] Guardando en: {output_path}", flush=True)

    rc = run_external("httrack", [url, "-O", str(output_path), "--depth=3", "--ext-depth=3"])
    if rc is None:
        return False
    if rc != 0:
        print(f"[!] HTTrack termino con error (codigo {rc}). El sitio no se descargo completamente.")
        return False
    print(f"\n[OK] Sitio descargado en: {output_path}")
    files = []
    try:
        files = sorted(str(f.relative_to(output_path)) for f in output_path.rglob("*") if f.is_file())
    except OSError:
        pass
    print(f"[+] Archivos descargados: {len(files)}")
    for f in files[:50]:
        print(f"    {f}")
    if len(files) > 50:
        print(f"    ... y {len(files) - 50} mas")
    text = (f"Web Downloader (HTTrack)\nURL: {url}\nCarpeta: {output_path}\n"
            f"Archivos descargados: {len(files)}\n\n" + "\n".join(files[:500]))
    finish_text_report("httrack", folder_name, "Web Downloader (HTTrack)", url, text,
                       want_pdf=want_pdf, txt_path=output_path)
    return True


# ---------------------------------------------------------------------------
# Modulos propios
# ---------------------------------------------------------------------------

WHATSAPP_NOTE = ("[i] Nota: WhatsApp no confirma públicamente si un número tiene cuenta sin sesión "
                 "autenticada o API oficial/de terceros. Usa los enlaces de arriba para verificarlo "
                 "manualmente.")


def _http_get(url, timeout=12, max_bytes=2 * 1024 * 1024):
    """
    GET con la biblioteca estandar. Devuelve (status, texto_html).
    Lanza urllib.error.URLError / OSError / ValueError si falla.
    """
    import urllib.request

    req = urllib.request.Request(url, headers={
        "User-Agent": HTTP_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "es,en;q=0.8",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(max_bytes + 1)
        status = getattr(resp, "status", None) or resp.getcode()
        charset = "utf-8"
        try:
            charset = resp.headers.get_content_charset() or "utf-8"
        except (AttributeError, LookupError):
            charset = "utf-8"
    if len(data) > max_bytes:
        data = data[:max_bytes]
    return status, data.decode(charset, errors="replace")


def _clean_text(value, max_len=600):
    """Quita caracteres de control y espacios repetidos de texto obtenido de la web."""
    value = "".join(ch if ch.isprintable() or ch == " " else " " for ch in (value or ""))
    value = " ".join(value.split())
    if len(value) > max_len:
        value = value[:max_len - 3] + "..."
    return value


def _wrap(text, width=54, indent="    "):
    import textwrap
    return textwrap.fill(text, width=width, initial_indent=indent, subsequent_indent=indent)


# ---------------------------------------------------------------------------
# WhatsApp OSINT
# ---------------------------------------------------------------------------

def _whatsapp_public_check(digits, timeout=10):
    """
    Consulta ligera de https://api.whatsapp.com/send?phone=<digits>.
    Solo devuelve metadatos observables (codigo HTTP y titulo). Nunca indica si el
    numero tiene cuenta: esa pagina responde igual para cualquier numero.
    """
    import urllib.error
    from html.parser import HTMLParser

    class _TitleParser(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.title = ""
            self.og_title = ""
            self._in_title = False

        def handle_starttag(self, tag, attrs):
            if tag == "title":
                self._in_title = True
            elif tag == "meta":
                a = dict(attrs)
                if (a.get("property") or "").lower() == "og:title":
                    self.og_title = a.get("content") or ""

        def handle_endtag(self, tag):
            if tag == "title":
                self._in_title = False

        def handle_data(self, data):
            if self._in_title:
                self.title += data

    url = f"https://api.whatsapp.com/send?phone={digits}"
    result = {"url": url, "status": None, "titulo": "", "error": ""}
    try:
        status, body = _http_get(url, timeout=timeout)
    except urllib.error.HTTPError as e:
        result["status"] = e.code
        result["error"] = f"HTTP {e.code}"
        return result
    except (urllib.error.URLError, OSError, ValueError) as e:
        reason = getattr(e, "reason", e)
        result["error"] = _clean_text(str(reason) or e.__class__.__name__, 120)
        return result
    parser = _TitleParser()
    try:
        parser.feed(body)
        parser.close()
    except Exception:  # HTML malformado: se informa sin titulo
        pass
    result["status"] = status
    result["titulo"] = _clean_text(parser.og_title or parser.title, 120)
    return result


def run_whatsapp(phone=None, check_web=True, want_pdf=None):
    """
    WhatsApp OSINT: datos verificables del numero (phonenumbers) y enlaces directos
    wa.me / api.whatsapp.com para verificar manualmente. No afirma que el numero
    tenga WhatsApp. Devuelve el dict del reporte o None si el numero no es valido.
    """
    if phone is None:
        phone = input("Telefono (ej. +12025550123 o 12025550123): ")
    raw = (phone or "").strip()
    if not raw:
        print("[!] El numero de telefono no puede estar vacio.")
        return None
    if normalize_phone_arg(raw) is None:
        print(f"[!] Numero no valido: '{_clean_text(raw, 60)}'.")
        print("[i] Usa el codigo de pais y solo digitos, por ejemplo: +12025550123 o 12025550123")
        return None

    info = phone_lookup(raw, save=False)
    if info is None:
        return None
    if not info["valido"]:
        print("[!] No se generan enlaces de WhatsApp para un numero que no es valido.")
        return None

    digits = info["e164"].lstrip("+")
    links = {
        "wa.me": f"https://wa.me/{digits}",
        "api": f"https://api.whatsapp.com/send?phone={digits}",
    }

    print("\n[+] WhatsApp OSINT")
    print(f"    Numero E.164        : {info['e164']}")
    print(f"    Formato internacional (solo digitos): {digits}")
    print("\n[+] Enlaces para verificar manualmente (abre el enlace en tu telefono o navegador):")
    print(f"    {links['wa.me']}")
    print(f"    {links['api']}")

    web = None
    if check_web:
        print("\n[*] Consultando la pagina publica de api.whatsapp.com (solo metadatos)...", flush=True)
        web = _whatsapp_public_check(digits)
        if web["error"] and web["status"] is None:
            print(f"[i] No se pudo consultar api.whatsapp.com: {web['error']}")
        else:
            print(f"    Codigo HTTP : {web['status']}")
            print(f"    Titulo      : {web['titulo'] or '(sin titulo)'}")
            if web["error"]:
                print(f"[i] La pagina respondio con error: {web['error']}")
        print("[i] Esta pagina responde igual para cualquier numero; no indica si tiene WhatsApp.")

    print("\n[i] Estado de la cuenta de WhatsApp: NO VERIFICADO.")
    print(WHATSAPP_NOTE)

    lines = [
        "WhatsApp OSINT - CazadorRecon v" + VERSION,
        f"Fecha: {datetime.now().isoformat(timespec='seconds')}",
        f"Entrada: {info['entrada']}",
        f"Numero: {info['numero']}",
        f"E.164: {info['e164']}",
        f"Internacional (solo digitos): {digits}",
        f"Numero valido: {'Si' if info['valido'] else 'No'}",
        f"Pais/Region: {info['pais_region']}",
        f"Ubicacion: {info['ubicacion']}",
        f"Operador: {info['operador']}",
        f"Tipo de linea: {info['tipo']}",
        f"Zona horaria: {info['zonas_horarias']}",
        "",
        "Enlaces para verificar manualmente:",
        f"  {links['wa.me']}",
        f"  {links['api']}",
    ]
    if web is not None:
        lines.append("")
        lines.append("Consulta publica de api.whatsapp.com (solo metadatos):")
        if web["error"] and web["status"] is None:
            lines.append(f"  Error de red: {web['error']}")
        else:
            lines.append(f"  Codigo HTTP: {web['status']}")
            lines.append(f"  Titulo: {web['titulo'] or '(sin titulo)'}")
            if web["error"]:
                lines.append(f"  Error: {web['error']}")
    lines += [
        "",
        "Estado de la cuenta de WhatsApp: NO VERIFICADO.",
        WHATSAPP_NOTE.replace("[i] ", "", 1),
        "",
    ]
    path = save_text("whatsapp", f"{sanitize_filename(digits, 'telefono')}_{timestamp()}.txt", "\n".join(lines))
    print(f"[+] Reporte guardado en: {path}")
    finish_text_report("whatsapp", path.stem, "WhatsApp OSINT", info["e164"], "\n".join(lines),
                       want_pdf=want_pdf, txt_path=path)
    return {"info": info, "digitos": digits, "enlaces": links, "web": web, "archivo": str(path)}


def whatsapp_osint(phone=None):
    """Opcion 4 del menu. Devuelve True si se genero el reporte."""
    return run_whatsapp(phone) is not None


# ---------------------------------------------------------------------------
# Telegram OSINT
# ---------------------------------------------------------------------------

TELEGRAM_USERNAME_RE = re.compile(r"[A-Za-z0-9_]{4,32}")
_TELEGRAM_URL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me|telegram\.dog)/(?:s/)?@?([^/?#\s]+)/?(?:[?#]\S*)?",
    re.IGNORECASE,
)


def normalize_telegram_username(value):
    """
    Acepta 'usuario', '@usuario', 't.me/usuario' o 'https://t.me/usuario'.
    Devuelve el username si cumple ^[A-Za-z0-9_]{4,32}$, o None.
    """
    raw = (value or "").strip()
    if not raw:
        return None
    m = _TELEGRAM_URL_RE.fullmatch(raw)
    if m:
        name = m.group(1)
    elif "://" in raw or "/" in raw or raw.lower().startswith(("t.me", "telegram.me")):
        return None
    else:
        name = raw[1:] if raw.startswith("@") else raw
    if not TELEGRAM_USERNAME_RE.fullmatch(name):
        return None
    return name


def _make_telegram_parser():
    from html.parser import HTMLParser

    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
    BLOCKS = ("tgme_page_title", "tgme_page_description", "tgme_page_extra", "tgme_page_context_link")

    class TelegramPageParser(HTMLParser):
        """Extrae metadatos og:* y los bloques tgme_page_* de una pagina t.me."""

        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.meta = {}
            self.blocks = {name: [] for name in BLOCKS}
            self.actions = []
            self.has_photo = False
            self._stack = []  # [(tag, clave_de_captura o None)]

        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            classes = (a.get("class") or "").split()
            if tag == "meta":
                prop = (a.get("property") or a.get("name") or "").lower()
                if prop in ("og:title", "og:description", "og:image") and prop not in self.meta:
                    self.meta[prop] = a.get("content") or ""
            if "tgme_page_photo_image" in classes:
                self.has_photo = True
            if tag == "br":
                self.handle_data(" ")
            if tag in VOID:
                return
            key = None
            for name in BLOCKS:
                if name in classes:
                    key = name
                    break
            if key is None and ("tgme_action_button_new" in classes or "tgme_action_button" in classes):
                key = "action"
            if key is not None:
                if key == "action":
                    self.actions.append([])
                else:
                    self.blocks[key].append([])
            self._stack.append((tag, key))

        def handle_startendtag(self, tag, attrs):
            self.handle_starttag(tag, attrs)
            if tag not in VOID:
                self.handle_endtag(tag)

        def handle_endtag(self, tag):
            for i in range(len(self._stack) - 1, -1, -1):
                if self._stack[i][0] == tag:
                    del self._stack[i:]
                    return

        def handle_data(self, data):
            for _, key in reversed(self._stack):
                if key is None:
                    continue
                if key == "action":
                    if self.actions:
                        self.actions[-1].append(data)
                elif self.blocks[key]:
                    self.blocks[key][-1].append(data)
                break

    return TelegramPageParser()


def parse_telegram_page(html_text, username=""):
    """
    Analiza el HTML de https://t.me/<username> y devuelve un dict con los datos
    publicos y una clasificacion honesta (existe / tipo aproximado).
    """
    parser = _make_telegram_parser()
    try:
        parser.feed(html_text or "")
        parser.close()
    except Exception:
        pass

    def joined(parts_list):
        return [_clean_text("".join(p)) for p in parts_list]

    og_title = _clean_text(parser.meta.get("og:title", ""))
    og_description = _clean_text(parser.meta.get("og:description", ""))
    og_image = _clean_text(parser.meta.get("og:image", ""), 400)
    titles = [t for t in joined(parser.blocks["tgme_page_title"]) if t]
    descriptions = [t for t in joined(parser.blocks["tgme_page_description"]) if t]
    extras = [t for t in joined(parser.blocks["tgme_page_extra"]) if t]
    context = [t for t in joined(parser.blocks["tgme_page_context_link"]) if t]
    actions = [t for t in joined(parser.actions) if t]

    title = titles[0] if titles else ""
    verified = "✔" in title
    title = _clean_text(title.replace("✔", ""))
    description = descriptions[0] if descriptions else ""

    generic_title = og_title.lower().startswith("telegram: contact @") or \
        og_title.lower().startswith("telegram: view @") or \
        og_title.lower().startswith("telegram: join ")
    generic_desc = bool(re.search(r"if you have telegram,? you can contact @", description, re.I))

    exists = bool(title) and not generic_desc
    if not title and generic_title:
        exists = False

    extra_text = " | ".join(extras)
    low = extra_text.lower()
    tipo = "desconocido"
    miembros = ""
    if exists:
        if "subscriber" in low:
            tipo = "canal"
        elif "member" in low:
            tipo = "grupo"
        elif "monthly users" in low or "start bot" in " ".join(actions).lower() or \
                (username and username.lower().endswith("bot")):
            tipo = "bot"
        elif any(e.startswith("@") for e in extras) or "send message" in " ".join(actions).lower():
            tipo = "usuario"
        else:
            tipo = "perfil publico (tipo no determinado)"
        counts = [e for e in extras if re.search(r"\d", e) and not e.startswith("@")]
        miembros = "; ".join(counts)

    # Descripcion generica de Telegram no aporta informacion propia.
    generic_profile_desc = bool(re.fullmatch(
        r"You can (contact|view and join) @\S+ right away\.", og_description or "", re.I))

    image = og_image
    image_default = "telegram.org/img/t_logo" in og_image

    return {
        "existe": exists,
        "tipo": tipo,
        "nombre": title or ("" if not exists else og_title),
        "descripcion": description if exists else "",
        "og_title": og_title,
        "og_description": "" if generic_profile_desc else og_description,
        "og_image": image,
        "imagen_generica": image_default,
        "extra": extra_text,
        "miembros": miembros,
        "verificado": verified,
        "acciones": actions,
        "contexto": context,
        "tiene_foto": parser.has_photo,
    }


def run_telegram(username=None, want_pdf=None):
    """
    Telegram OSINT: consulta la pagina publica https://t.me/<username> con la
    biblioteca estandar y guarda un reporte en results/telegram/.
    Devuelve el dict del reporte, o None si el usuario no es valido o falla la consulta.
    """
    import urllib.error

    if username is None:
        username = input("Usuario Telegram (@usuario, usuario o https://t.me/usuario): ")
    name = normalize_telegram_username(username)
    if name is None:
        print(f"[!] Usuario de Telegram no valido: '{_clean_text(username, 60)}'.")
        print("[i] Usa 4-32 caracteres: letras, numeros y guion bajo. Ejemplos: @telegram, telegram, https://t.me/telegram")
        return None

    url = f"https://t.me/{name}"
    print(f"\n[+] Consultando Telegram: {url}", flush=True)
    try:
        status, body = _http_get(url)
    except urllib.error.HTTPError as e:
        print(f"[!] Telegram respondio con error HTTP {e.code} para @{name}.")
        return None
    except (urllib.error.URLError, OSError, ValueError) as e:
        reason = getattr(e, "reason", e)
        print(f"[!] No se pudo conectar con t.me: {_clean_text(str(reason) or e.__class__.__name__, 120)}")
        print("[i] Revisa tu conexion a internet e intentalo de nuevo.")
        return None

    data = parse_telegram_page(body, name)
    data["username"] = name
    data["url"] = url
    data["http_status"] = status

    print("\n[+] Telegram OSINT")
    print(f"    Usuario     : @{name}")
    if data["existe"]:
        print("    Estado      : Perfil publico encontrado en t.me")
        print(f"    Tipo aprox. : {data['tipo']}")
        print(f"    Nombre      : {data['nombre'] or '(sin nombre)'}" + (" (verificado ✔)" if data["verificado"] else ""))
        desc = data["descripcion"] or data["og_description"]
        if desc:
            print("    Descripcion :")
            print(_wrap(desc, width=72, indent="        "))
        else:
            print("    Descripcion : (sin descripcion publica)")
        if data["extra"]:
            print(f"    Detalle     : {data['extra']}")
        if data["miembros"]:
            print(f"    Miembros    : {data['miembros']}")
    else:
        print("    Estado      : No encontrado o sin perfil publico")
        print("    [i] t.me muestra la pagina generica 'Telegram: Contact @...'. El usuario puede")
        print("        no existir, estar sin reclamar o no tener pagina publica.")
    print(f"    URL         : {url}")
    if data["og_image"] and data["existe"] and not data["imagen_generica"]:
        print(f"    Imagen      : {data['og_image']}")
    elif data["existe"]:
        print("    Imagen      : (sin foto de perfil publica)")

    lines = [
        "Telegram OSINT - CazadorRecon v" + VERSION,
        f"Fecha: {datetime.now().isoformat(timespec='seconds')}",
        f"Usuario: @{name}",
        f"URL: {url}",
        f"Codigo HTTP: {status}",
    ]
    if data["existe"]:
        lines += [
            "Estado: Perfil publico encontrado en t.me",
            f"Tipo aproximado: {data['tipo']}",
            f"Nombre: {data['nombre'] or '(sin nombre)'}",
            f"Verificado: {'Si' if data['verificado'] else 'No'}",
            f"Descripcion: {data['descripcion'] or data['og_description'] or '(sin descripcion publica)'}",
            f"Detalle: {data['extra'] or '-'}",
            f"Miembros/suscriptores: {data['miembros'] or '-'}",
            f"Imagen: {data['og_image'] if data['og_image'] and not data['imagen_generica'] else '(sin foto de perfil publica)'}",
        ]
    else:
        lines += [
            "Estado: No encontrado o sin perfil publico",
            "Nota: t.me muestra la pagina generica 'Telegram: Contact @...'. El usuario puede "
            "no existir, estar sin reclamar o no tener pagina publica.",
        ]
    lines += [
        f"og:title: {data['og_title'] or '-'}",
        "",
    ]
    path = save_text("telegram", f"{sanitize_filename(name, 'telegram')}_{timestamp()}.txt", "\n".join(lines))
    data["archivo"] = str(path)
    print(f"[+] Reporte guardado en: {path}")
    finish_text_report("telegram", path.stem, "Telegram OSINT", "@" + name, "\n".join(lines),
                       want_pdf=want_pdf, txt_path=path)
    return data


def telegram_osint(user=None):
    """Opcion 5 del menu. Devuelve True si se genero el reporte."""
    return run_telegram(user) is not None


def tiktok_osint(username=None, want_pdf=None):
    if username is None:
        username = input("Usuario de TikTok (sin @): ")
    username = (username or "").strip().lstrip("@").strip()
    if not username:
        print("[!] El usuario de TikTok no puede estar vacio.")
        return None
    if not re.fullmatch(r"[A-Za-z0-9._]{1,24}", username):
        print("[!] Usuario de TikTok no valido. Usa solo letras, numeros, punto y guion bajo.")
        return None

    print(f"\n[+] Buscando en TikTok: @{username}")
    url = f"https://www.tiktok.com/@{username}"
    print(f"[+] URL: {url}")
    print("[i] Abre el enlace manualmente o usa un navegador.")

    content = (
        f"TikTok OSINT\n"
        f"Usuario: @{username}\n"
        f"URL: {url}\n"
        f"Fecha: {datetime.now().isoformat(timespec='seconds')}\n"
        f"Nota: abre el enlace manualmente o usa un navegador.\n"
    )
    path = save_text("tiktok", f"{sanitize_filename(username, 'tiktok')}_{timestamp()}.txt", content)
    print(f"[+] Nota guardada en: {path}")
    finish_text_report("tiktok", path.stem, "TikTok OSINT", "@" + username, content, want_pdf=want_pdf, txt_path=path)
    return path


_VERIPHONE_UNSET = object()  # la clave aun no se resolvio en esta ejecucion


def phone_lookup(phone, save=True, want_pdf=None, veriphone_api_key=_VERIPHONE_UNSET):
    """
    Info de telefono usando phonenumbers directamente (sin shell).
    Devuelve un dict con los datos, o None si el numero no es valido.
    """
    # CLI --phone / llamada directa: resolver la clave antes de usar phonenumbers.
    # Si el menu ya la resolvio (incluso "" = omitida), no se vuelve a preguntar.
    if save and veriphone_api_key is _VERIPHONE_UNSET:
        veriphone_api_key = resolve_veriphone_key_for_run()

    phonenumbers = ensure_python_package("phonenumbers")
    if phonenumbers is None:
        return None
    try:
        from phonenumbers import carrier, geocoder, timezone
    except ImportError:
        print("[!] La libreria 'phonenumbers' esta incompleta. Reinstalala con: pip install --force-reinstall phonenumbers")
        return None

    raw = (phone or "").strip()
    if not raw:
        print("[!] El numero de telefono no puede estar vacio.")
        return None

    # Solo caracteres de telefono; agrega '+' si falta. Letras, ';' u opciones se rechazan.
    number = normalize_phone_arg(raw)
    if number is None:
        print(f"[!] Numero no valido: '{_clean_text(raw, 60)}'.")
        print("[i] Usa el codigo de pais y solo digitos, por ejemplo: +12025550123 o 12025550123")
        return None
    _note_added_plus(raw, number)

    try:
        parsed = phonenumbers.parse(number, None)
    except phonenumbers.NumberParseException as e:
        print(f"[!] Numero no valido: '{_clean_text(raw, 60)}'.")
        print("[i] Usa formato internacional con codigo de pais, por ejemplo: +12025550123")
        print(f"[i] Detalle: {e}")
        return None

    valid = phonenumbers.is_valid_number(parsed)
    info = {
        "entrada": raw,
        "numero": phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.INTERNATIONAL),
        "e164": phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164),
        "valido": valid,
        "pais_region": phonenumbers.region_code_for_number(parsed) or "Desconocido",
        "ubicacion": geocoder.description_for_number(parsed, "es") or "Desconocida",
        "operador": carrier.name_for_number(parsed, "es") or "Desconocido",
        "zonas_horarias": ", ".join(timezone.time_zones_for_number(parsed)) or "Desconocida",
        "tipo": _phone_type_name(phonenumbers, phonenumbers.number_type(parsed)),
    }

    print(f"\n[+] Informacion de: {info['numero']}")
    print(f"    Numero valido : {'Si' if valid else 'No'}")
    print(f"    Pais/Region   : {info['pais_region']}")
    print(f"    Ubicacion     : {info['ubicacion']}")
    print(f"    Operador      : {info['operador']}")
    print(f"    Zona horaria  : {info['zonas_horarias']}")
    print(f"    Tipo de linea : {info['tipo']}")
    if not valid:
        print("[!] El numero se pudo leer pero no parece un numero valido.")

    # Veriphone (opcional) y enlace a Spy Dialer: solo en Info de Telefono (save=True), no en WhatsApp.
    extra = ""
    if save:
        extra = phone_extra_sections(info["e164"], veriphone_api_key=veriphone_api_key or None)
        print(extra, end="")

    if save:
        content = "Info de Telefono - CazadorRecon v" + VERSION + "\n"
        content += f"Fecha: {datetime.now().isoformat(timespec='seconds')}\n"
        for key, value in info.items():
            content += f"{key}: {value}\n"
        content += extra
        path = save_text("phone", f"{sanitize_filename(info['e164'], 'telefono')}_{timestamp()}.txt", content)
        info["archivo"] = str(path)
        print(f"[+] Resultado guardado en: {path}")
        finish_text_report("phone", path.stem, "Info de Telefono", info["e164"], content,
                           want_pdf=want_pdf, txt_path=path)
    return info


def _phone_type_name(phonenumbers, ntype):
    names = {
        phonenumbers.PhoneNumberType.FIXED_LINE: "Fijo",
        phonenumbers.PhoneNumberType.MOBILE: "Movil",
        phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE: "Fijo o movil",
        phonenumbers.PhoneNumberType.TOLL_FREE: "Gratuito",
        phonenumbers.PhoneNumberType.PREMIUM_RATE: "Tarifa premium",
        phonenumbers.PhoneNumberType.VOIP: "VoIP",
        phonenumbers.PhoneNumberType.PERSONAL_NUMBER: "Numero personal",
        phonenumbers.PhoneNumberType.PAGER: "Pager",
        phonenumbers.PhoneNumberType.UAN: "UAN",
        phonenumbers.PhoneNumberType.VOICEMAIL: "Buzon de voz",
    }
    return names.get(ntype, "Desconocido")


# ---------------------------------------------------------------------------
# Veriphone (opcional, VERIPHONE_API_KEY) y enlace rapido a Spy Dialer
# Se agregan a Info de Telefono (opcion 8) y PhoneInfoga (opcion 9).
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Clave de Veriphone guardada localmente (fuera del repositorio)
# ---------------------------------------------------------------------------

CAZADOR_CONFIG_FILE = "config.json"


def cazador_config_dir():
    """
    Carpeta privada de configuracion, SIEMPRE fuera del repositorio:
    $CAZADOR_CONFIG_DIR si esta definida; si no, $XDG_CONFIG_HOME/cazadorrecon
    (o ~/.config/cazadorrecon).
    """
    override = os.environ.get("CAZADOR_CONFIG_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base / "cazadorrecon"


def cazador_config_path():
    return cazador_config_dir() / CAZADOR_CONFIG_FILE


def _chmod_quiet(path, mode):
    """chmod de mejor esfuerzo (algunos sistemas de archivos / proot lo ignoran)."""
    try:
        os.chmod(path, mode)
    except (OSError, NotImplementedError):
        pass


def load_cazador_config():
    """Lee config.json. Devuelve {} si no existe, no se puede leer o esta danado."""
    import json

    path = cazador_config_path()
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def save_cazador_config(data):
    """
    Guarda config.json de forma atomica (temporal 0600 + os.replace) en una carpeta 0700.
    Devuelve True si se guardo.
    """
    import json
    import tempfile

    folder = cazador_config_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        _chmod_quiet(folder, 0o700)
        fd, tmp = tempfile.mkstemp(prefix=".config.", suffix=".tmp", dir=str(folder))
        try:
            _chmod_quiet(tmp, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.write("\n")
                f.flush()
                try:
                    os.fsync(f.fileno())
                except OSError:
                    pass
            _chmod_quiet(tmp, 0o600)
            os.replace(tmp, folder / CAZADOR_CONFIG_FILE)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        _chmod_quiet(folder / CAZADOR_CONFIG_FILE, 0o600)
        return True
    except OSError as e:
        print(f"[!] No se pudo guardar la configuracion en {folder}: {e.__class__.__name__}")
        return False


def _saved_veriphone_key():
    value = load_cazador_config().get("veriphone_api_key", "")
    return value.strip() if isinstance(value, str) else ""


def get_veriphone_api_key():
    """Clave de Veriphone: VERIPHONE_API_KEY (si no esta vacia) > config.json guardado > ''."""
    env = os.environ.get("VERIPHONE_API_KEY", "").strip()
    if env:
        return env
    return _saved_veriphone_key()


def _stdio_is_tty():
    try:
        return bool(sys.stdin.isatty()) and bool(sys.stdout.isatty())
    except (AttributeError, ValueError, OSError):
        return False


def _running_under_tests():
    """Evita que las pruebas existentes abran el aviso o toquen ~/.config real."""
    return "unittest" in sys.modules and not os.environ.get("CAZADOR_CONFIG_DIR", "").strip()


def _read_hidden_key(prompt):
    """Lee la clave sin mostrarla en pantalla. Devuelve None si se cancela (Ctrl+C / EOF)."""
    import getpass

    try:
        return getpass.getpass(prompt)
    except (EOFError, KeyboardInterrupt):
        print("\n[i] Clave de Veriphone sin cambios.")
        return None


def _store_veriphone_key(key):
    """Guarda (o borra, si key esta vacia) la clave en config.json fuera del repositorio."""
    data = load_cazador_config()
    data.pop("veriphone_prompted", None)  # ya no se usa: solo importa si hay una clave guardada
    if key:
        data["veriphone_api_key"] = key
    else:
        data.pop("veriphone_api_key", None)
    return save_cazador_config(data)


def maybe_prompt_veriphone_key_once(force=False):
    """
    Solo para --set-veriphone-key (force=True): pide la clave con entrada oculta y la guarda
    o la cambia; Enter vacio borra la clave guardada. Sin force no hace nada: las opciones 8 y 9
    usan resolve_veriphone_key_for_run().
    """
    if not force:
        return False
    path = cazador_config_path()
    saved = _saved_veriphone_key()
    print()
    print("[*] Clave de Veriphone")
    if saved:
        print("    Ya hay una clave guardada. Escribe la nueva para cambiarla, o pulsa Enter para borrarla.")
    print("    Sirve para mostrar operador, region/ciudad y tipo de linea en Info de Telefono y PhoneInfoga.")
    print(f"    Se guarda SOLO en este dispositivo, en: {path}")
    print("    Nunca se sube a GitHub y nunca aparece en pantalla, reportes ni PDF.")
    print("    Lo que escribas o pegues queda oculto. Consiguela gratis en https://veriphone.io (1,000 consultas/mes).")
    if saved:
        prompt = "Clave de Veriphone (oculta, Enter para borrarla): "
    else:
        print("    Pulsa Enter para cancelar.")
        prompt = "Clave de Veriphone (oculta, Enter para cancelar): "

    entered = _read_hidden_key(prompt)
    if entered is None:
        return False  # cancelado: no se toca la clave guardada
    key = entered.strip()
    if not key and not saved:
        print("[i] Sin cambios.")
        return False
    if not _store_veriphone_key(key):
        return False
    if key:
        print(f"[+] Clave de Veriphone guardada en {path} (solo en este dispositivo).")
    else:
        print("[+] Clave de Veriphone guardada borrada.")
    return True


VERIPHONE_SAVE_PROMPT = "Quieres guardar esta API key para no volver a escribirla? (yes/no): "


def _ask_save_veriphone_key():
    """Pregunta yes/no (mismas respuestas que ask_want_pdf). 3 intentos; invalido, EOF o Ctrl+C = no."""
    for _ in range(3):
        try:
            ans = input(VERIPHONE_SAVE_PROMPT).strip().lower()
        except EOFError:
            print()
            return False
        except KeyboardInterrupt:
            print("\n[i] No se guardo la clave.")
            return False
        if ans in _PDF_YES:
            return True
        if ans in _PDF_NO:
            return False
        print("[!] Responde yes o no.")
    return False


def resolve_veriphone_key_for_run():
    """
    Clave de Veriphone para UNA ejecucion de la opcion 8 (Info de Telefono) o 9 (PhoneInfoga).
    1. VERIPHONE_API_KEY si no esta vacia (sin preguntar).
    2. Clave guardada en config.json (sin preguntar).
    3. Si no hay ninguna y es una terminal interactiva: pide la clave (oculta).
       - Clave + yes: se guarda en config.json (fuera del repositorio) y no se vuelve a preguntar.
       - Clave + no: se usa solo en memoria para esta ejecucion; la proxima vez se pregunta otra vez.
       - Enter / Ctrl+C / EOF: se omite Veriphone en esta ejecucion y se preguntara otra vez.
    Devuelve la clave o "" si no hay. Nunca pone la clave en os.environ ni la muestra.
    """
    key = get_veriphone_api_key()
    if key:
        return key
    if _running_under_tests() or not _stdio_is_tty():
        return ""
    print()
    print("[*] Clave de Veriphone (opcional)")
    print("    Sirve para mostrar operador, region/ciudad y tipo de linea en esta consulta.")
    print("    Lo que escribas o pegues queda oculto. Pulsa Enter para omitir Veriphone esta vez.")
    print("    Consiguela gratis en https://veriphone.io (1,000 consultas/mes, sin tarjeta).")
    entered = _read_hidden_key("Clave de Veriphone (oculta, Enter para omitir): ")
    if entered is None:
        print("[i] Veriphone omitido en esta consulta.")
        return ""
    key = entered.strip()
    if not key:
        print("[i] Veriphone omitido en esta consulta. Se volvera a preguntar la proxima vez.")
        return ""
    if _ask_save_veriphone_key():
        if _store_veriphone_key(key):
            print(f"[+] Clave de Veriphone guardada en {cazador_config_path()} (solo en este dispositivo, nunca en GitHub).")
        else:
            print("[i] No se pudo guardar la clave; se usa solo en esta consulta.")
    else:
        print("[i] Clave usada solo en esta consulta; no se guardo. Se volvera a preguntar la proxima vez.")
    return key


VERIPHONE_ENDPOINT = "https://api.veriphone.io/v3/verify"
VERIPHONE_TIMEOUT = 15
VERIPHONE_HINT = ('[i] Veriphone: no hay clave guardada. Para ver operador, region/ciudad y tipo de linea: '
                  'python cazadorrecon.py --set-veriphone-key o export VERIPHONE_API_KEY="tu_clave" '
                  '(1,000 consultas gratis/mes en veriphone.io, sin tarjeta).')
VERIPHONE_PORTABILITY_NOTE = ("Nota: la consulta estandar indica el operador original del rango. "
                              "El operador actual tras portabilidad (mode=current) es de pago en Veriphone.")
SPYDIALER_URL = "https://www.spydialer.com/"

_VERIPHONE_TYPES = {
    "mobile": "Movil",
    "fixed_line": "Fijo",
    "voip": "VoIP",
    "toll_free": "Gratuito",
    "fixed_line_or_mobile": "Fijo o movil",
    "premium_rate": "Tarifa premium",
    "shared_cost": "Costo compartido",
    "personal_number": "Numero personal",
    "pager": "Pager",
    "uan": "UAN",
    "voicemail": "Buzon de voz",
    "short_code": "Codigo corto",
    "emergency": "Emergencia",
}

_VERIPHONE_HTTP_ERRORS = {
    400: "Veriphone rechazo la consulta (HTTP 400): parametro faltante o no valido.",
    401: "Veriphone no reconoce la clave (HTTP 401). Revisa tu clave de Veriphone (VERIPHONE_API_KEY o la clave guardada).",
    402: "Veriphone: sin creditos disponibles (HTTP 402). Espera al reinicio mensual o revisa tu plan.",
    403: "Veriphone: la cuenta aun no tiene el correo confirmado (HTTP 403).",
    404: "Veriphone respondio HTTP 404.",
    429: "Veriphone: demasiadas consultas (HTTP 429). Intenta mas tarde.",
}


def _veriphone_request(url, headers=None, timeout=VERIPHONE_TIMEOUT):
    """GET a Veriphone con urllib (sin dependencias). Devuelve (status, bytes); los errores HTTP devuelven su cuerpo."""
    import urllib.error
    import urllib.request

    req = urllib.request.Request(url, headers=dict(headers or {}), method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return (getattr(resp, "status", None) or resp.getcode()), resp.read(1024 * 1024)
    except urllib.error.HTTPError as e:
        try:
            body = e.read(1024 * 1024)
        except Exception:
            body = b""
        return e.code, body


def _veriphone_text(value, key, max_len=120):
    """Texto limpio de la respuesta, sin la clave si apareciera por accidente."""
    if value is None or isinstance(value, (dict, list)):
        return ""
    if isinstance(value, bool):
        return "Si" if value else "No"
    return _redact_secret(_clean_text(str(value), max_len), key)


def veriphone_lookup(number, api_key=None, requester=None):
    """
    Consulta estandar de Veriphone v3 (1 credito; sin mode=current).
    La clave se lee de VERIPHONE_API_KEY y se envia solo en la cabecera Authorization: Bearer.
    Devuelve {"status": "skipped" | "ok" | "invalid" | "error", "message": str, "data": dict}.
    La clave nunca aparece en los mensajes (se redacta).
    """
    import json
    import socket
    import urllib.parse

    key = (api_key if api_key is not None else get_veriphone_api_key()).strip()
    if not key:
        return {"status": "skipped", "message": VERIPHONE_HINT, "data": {}}

    def fail(msg):
        return {"status": "error", "message": _redact_secret(msg, key), "data": {}}

    phone = normalize_phone_arg(number) or str(number or "").strip()
    url = VERIPHONE_ENDPOINT + "?" + urllib.parse.urlencode({"phone": phone})
    headers = {
        "Authorization": "Bearer " + key,
        "Accept": "application/json",
        "User-Agent": HTTP_USER_AGENT,
    }
    requester = requester or _veriphone_request
    try:
        status, body = requester(url, headers=headers, timeout=VERIPHONE_TIMEOUT)
    except (socket.timeout, TimeoutError):
        return fail("Veriphone no respondio a tiempo (tiempo de espera agotado).")
    except Exception as e:
        reason = getattr(e, "reason", e)
        if isinstance(reason, (socket.timeout, TimeoutError)):
            return fail("Veriphone no respondio a tiempo (tiempo de espera agotado).")
        detail = _clean_text(str(reason) or e.__class__.__name__, 160)
        return fail(f"No se pudo consultar Veriphone: {detail}")

    try:
        payload = json.loads(body.decode("utf-8", errors="replace") if isinstance(body, (bytes, bytearray)) else body)
    except (ValueError, AttributeError, TypeError):
        payload = None

    try:
        status = int(status)
    except (TypeError, ValueError):
        status = 0

    if status != 200:
        msg = _VERIPHONE_HTTP_ERRORS.get(status)
        if msg is None:
            if 500 <= status <= 599:
                msg = f"Veriphone tuvo un error interno (HTTP {status}). Intenta mas tarde."
            else:
                msg = f"Veriphone respondio HTTP {status}."
        if isinstance(payload, dict) and payload.get("message"):
            msg += " " + _veriphone_text(payload.get("message"), key, 200)
        return fail(msg)

    if not isinstance(payload, dict):
        return fail("Veriphone devolvio una respuesta que no es JSON valido.")

    api_status = str(payload.get("status") or "").lower()
    if api_status and api_status != "success":
        detail = _veriphone_text(payload.get("message"), key, 200)
        return fail("Veriphone no pudo verificar el numero." + (f" {detail}" if detail else ""))

    data = {}
    for field in ("phone", "phone_type", "phone_region", "country", "country_code", "country_prefix",
                  "international_number", "local_number", "e164", "carrier", "reason"):
        data[field] = _veriphone_text(payload.get(field), key)
    tz = payload.get("timezone", payload.get("timezones"))
    if isinstance(tz, (list, tuple)):
        data["timezone"] = ", ".join(t for t in (_veriphone_text(x, key, 60) for x in tz) if t)
    else:
        data["timezone"] = _veriphone_text(tz, key, 200)
    valid = payload.get("phone_valid")
    data["phone_valid"] = valid if isinstance(valid, bool) else None

    if valid is False:
        reason = data.get("reason")
        msg = "Veriphone indica que el numero no es valido." + (f" Motivo: {reason}." if reason else "")
        return {"status": "invalid", "message": _redact_secret(msg, key), "data": data}
    return {"status": "ok", "message": "", "data": data}


def _veriphone_type_label(phone_type):
    raw = (phone_type or "").strip()
    if not raw:
        return "Desconocido"
    label = _VERIPHONE_TYPES.get(raw.lower())
    return f"{label} ({raw})" if label else raw


def format_veriphone_section(result):
    """Lineas de la seccion Veriphone para pantalla, .txt y PDF."""
    lines = ["", "[+] Veriphone (operador, region y tipo de linea):"]
    status = result.get("status")
    if status == "skipped":
        lines[1] = "[i] Veriphone (opcional):"
        lines.append("    " + result.get("message", VERIPHONE_HINT).replace("[i] ", "", 1))
        return lines
    if status == "error":
        lines.append("    [!] " + result.get("message", "No se pudo consultar Veriphone."))
        return lines
    data = result.get("data") or {}
    if status == "invalid":
        lines.append("    Numero valido : No")
        lines.append("    " + result.get("message", ""))
        if data.get("country") or data.get("country_code"):
            lines.append(f"    Pais          : {_country_label(data)}")
        return lines

    def val(v):
        return v if v else "Desconocido"

    lines.append(f"    Numero valido : {'Si' if data.get('phone_valid') else 'Desconocido'}")
    lines.append(f"    Pais          : {_country_label(data)}")
    lines.append(f"    Region/Ciudad : {val(data.get('phone_region'))}")
    lines.append(f"    Operador      : {val(data.get('carrier'))}")
    lines.append(f"    Tipo de linea : {_veriphone_type_label(data.get('phone_type'))}")
    lines.append(f"    Zona horaria  : {val(data.get('timezone'))}")
    lines.append(f"    E.164         : {val(data.get('e164') or data.get('phone'))}")
    if data.get("international_number"):
        lines.append(f"    Internacional : {data['international_number']}")
    if data.get("local_number"):
        lines.append(f"    Formato local : {data['local_number']}")
    lines.append("    " + VERIPHONE_PORTABILITY_NOTE)
    return lines


def _country_label(data):
    country = data.get("country") or ""
    code = data.get("country_code") or ""
    if country and code:
        return f"{country} ({code})"
    return country or code or "Desconocido"


def nanp_display_number(number):
    """Si el numero es +1 seguido de 10 digitos (NANP), devuelve 'XXX-XXX-XXXX'; si no, None."""
    clean = normalize_phone_arg(number)
    if not clean:
        return None
    digits = clean[1:]
    if len(digits) == 11 and digits.startswith("1"):
        d = digits[1:]
        return f"{d[:3]}-{d[3:6]}-{d[6:]}"
    return None


def format_spydialer_section(number):
    """Enlace rapido a Spy Dialer (solo +1). No consulta ni extrae datos del sitio."""
    display = nanp_display_number(number)
    if not display:
        return ["", "[i] Spy Dialer: solo cubre numeros de EE. UU. (+1); no se muestra el enlace."]
    return [
        "",
        "[+] Spy Dialer (solo EE. UU., gratis, sin API oficial):",
        f"    Numero para copiar y pegar: {display}",
        SPYDIALER_URL,
        "    Abre el enlace y pega el numero en el buscador (el enlace no lo envia solo).",
    ]


def phone_extra_sections(number, veriphone_requester=None, veriphone_api_key=None):
    """Secciones extra (Veriphone + Spy Dialer) para Info de Telefono y PhoneInfoga. Nunca lanza errores."""
    try:
        result = veriphone_lookup(number, api_key=veriphone_api_key, requester=veriphone_requester)
    except Exception as e:  # defensa extra: nunca romper la herramienta
        key = get_veriphone_api_key()
        result = {"status": "error", "data": {},
                  "message": _redact_secret(f"No se pudo consultar Veriphone: {e.__class__.__name__}", key)}
    lines = format_veriphone_section(result) + format_spydialer_section(number)
    return "\n".join(lines) + "\n"


def normalize_phone_arg(phone):
    """
    Valida un numero para pasarlo como argumento. Devuelve el numero limpio
    (siempre con '+' inicial y solo digitos) o None si no es valido o parece una
    opcion/inyeccion. Si la entrada solo tiene caracteres de telefono pero no
    empieza con '+', se agrega el '+' automaticamente.
    """
    raw = (phone or "").strip()
    if not raw or raw.startswith("-"):
        return None
    if not re.fullmatch(r"\+?[0-9\s().\-]+", raw):
        return None
    digits = re.sub(r"\D", "", raw)
    if not (5 <= len(digits) <= 15):
        return None
    return "+" + digits


def _note_added_plus(phone, number):
    """Avisa en pantalla cuando se agrego el '+' inicial automaticamente."""
    raw = (phone or "").strip()
    if number and raw and not raw.startswith("+"):
        print(f"[i] Sin '+': usando {number}")


def run_phoneinfoga(phone=None, want_pdf=None, veriphone_api_key=_VERIPHONE_UNSET):
    """Ejecuta 'phoneinfoga scan -n <numero>' y guarda la salida en results/phoneinfoga/."""
    # Clave de Veriphone antes de pedir el telefono y antes de ejecutar PhoneInfoga.
    if veriphone_api_key is _VERIPHONE_UNSET:
        veriphone_api_key = resolve_veriphone_key_for_run()
    if phone is None:
        phone = input("Telefono (ej. +12025550123 o 12025550123): ")
    number = normalize_phone_arg(phone)
    if number is None:
        print(f"[!] Numero no valido: '{_clean_text((phone or '').strip(), 60)}'.")
        print("[i] Usa el codigo de pais y solo digitos, por ejemplo: +12025550123 o 12025550123")
        return False
    _note_added_plus(phone, number)

    binary = ensure_tool("phoneinfoga")
    if not binary:
        return False

    print(f"\n[+] Ejecutando PhoneInfoga para: {number}", flush=True)
    try:
        result = subprocess.run([binary, "scan", "-n", number], check=False,
                                capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError as e:
        print(f"[!] No se pudo ejecutar phoneinfoga: {e}")
        if is_termux():
            print("[i] En Termux/Android el binario Linux de PhoneInfoga puede no funcionar.")
        return False
    output = (result.stdout or "") + (result.stderr or "")
    if output:
        print(output, end="" if output.endswith("\n") else "\n")
    if result.returncode != 0:
        return report_result("phoneinfoga", result.returncode)
    # Veriphone (opcional) y enlace a Spy Dialer, despues de la salida propia de PhoneInfoga.
    extra = phone_extra_sections(number, veriphone_api_key=veriphone_api_key or None)
    print(extra, end="")
    if output and not output.endswith("\n"):
        output += "\n"
    output += extra
    path = save_text("phoneinfoga", f"{sanitize_filename(number, 'telefono')}_{timestamp()}.txt", output)
    ok = report_result("phoneinfoga", 0, path)
    finish_text_report("phoneinfoga", path.stem, "PhoneInfoga", number, output, want_pdf=want_pdf, txt_path=path)
    return ok


# ---------------------------------------------------------------------------
# Animacion de inicio: el cazador le dispara a un ave (ASCII, <= 58 columnas)
# ---------------------------------------------------------------------------

ANIMATION_MAX_WIDTH = 58
ANIMATION_FRAME_DELAY = 0.18   # 12 cuadros x 0.18 s ~= 2.2 s
ANIMATION_FINAL_PAUSE = 0.6

HUNTER_ANIMATION_FRAMES = (
    '                                               \\ __ /\n                                                (o)<\n                                                 /\\\n\n    __\n   /__\\\n  (o  o)\n   \\__/\n    ||/\\=\n   /||\\\n    ||\n________________________________________________________',
    '\n                                            __\n                                          <(o)\n                                           /  \\\n    __\n   /__\\\n  (o  o)\n   \\__/\n    ||/\\=\n   /||\\\n    ||\n________________________________________________________',
    '                                     \\ __ /\n                                      (o)<\n                                       /\\\n\n    __   /\n   /__\\ /\n  (o  o)/\n   \\__//\n    ||/\n   /||\\\n    ||\n________________________________________________________',
    '\n                                   __\n                                 <(o)\n                                  /  \\\n    __\n   /__\\\n  (o  o)____/\n   \\__/\n    ||\n   /||\\\n    ||\n________________________________________________________',
    '                              \\ __ /\n                               (o)<\n              * BANG!           /\\\n\n    __\n   /__\\\n  (o  o)____/\n   \\__/\n    ||\n   /||\\\n    ||\n________________________________________________________',
    '                                __\n                              <(o)\n                 - -           /  \\\n\n    __\n   /__\\\n  (o  o)____/\n   \\__/\n    ||\n   /||\\\n    ||\n________________________________________________________',
    '                              \\ __ /\n                      - - -    (o)<\n                                /\\\n\n    __\n   /__\\\n  (o  o)____/\n   \\__/\n    ||\n   /||\\\n    ||\n________________________________________________________',
    "                           *  \\    / '\n                        POW!   (xx)\n                               /  \\  . '\n\n    __\n   /__\\\n  (o  o)____/\n   \\__/\n    ||\n   /||\\\n    ||\n________________________________________________________",
    "\n                            *  .  '   *\n\n                                 \\  /\n    __                           (xx) '\n   /__\\                           ][\n  (o  o)____/\n   \\__/\n    ||\n   /||\\\n    ||\n________________________________________________________",
    "\n\n\n\n    __   /                       .  '\n   /__\\ /\n  (o  o)/                           \\  /\n   \\__//                            (xx)\n    ||/                              ][\n   /||\\\n    ||\n________________________________________________________",
    "\n\n\n\n    __\n   /__\\\n  (o  o)\n   \\__/                                 ' .\n    ||/\\=                             \\  /\n   /||\\                               (xx)\n    ||                             *   ][\n________________________________________________________",
    "\n\n    =========================================\n      ____                                _\n     / ___|__ _ ______ _  __| | ___  _ __\n    | |   / _` |_  / _` |/ _` |/ _ \\| '__|\n    | |__| (_| |/ / (_| | (_| | (_) | |\n     \\____\\__,_/___\\__,_|\\__,_|\\___/|_|\n\n      C a z a d o r R e c o n   v21.0\n    =========================================\n      OSINT para Termux y Linux",
)


def hunter_animation_frames():
    """Devuelve la lista de cuadros (texto multilinea) de la animacion."""
    return list(HUNTER_ANIMATION_FRAMES)


def play_hunter_animation(delay=ANIMATION_FRAME_DELAY, stream=None):
    """
    Muestra la animacion del cazador disparandole a un ave, redibujando con ANSI.
    Ctrl+C la salta limpiamente. Devuelve True si se reprodujo completa, False si se salto.
    """
    import time

    stream = stream or sys.stdout
    frames = hunter_animation_frames()
    try:
        for i, frame in enumerate(frames):
            stream.write("\033[H\033[2J")
            stream.write(frame + "\n")
            stream.flush()
            last = i == len(frames) - 1
            time.sleep(ANIMATION_FINAL_PAUSE if last else delay)
    except KeyboardInterrupt:
        try:
            stream.write("\033[H\033[2J")
            stream.flush()
        except (OSError, ValueError):
            pass
        return False
    except (OSError, ValueError):
        return False
    return True


def should_play_animation(no_anim=False):
    """Solo en terminal interactiva (stdin y stdout son TTY) y sin --no-anim."""
    if no_anim:
        return False
    try:
        return bool(sys.stdout.isatty() and sys.stdin.isatty())
    except (AttributeError, ValueError):
        return False


# ---------------------------------------------------------------------------
# Menu interactivo
# ---------------------------------------------------------------------------

MENU_OPTIONS = [
    ("1", "Sherlock"),
    ("2", "Maigret"),
    ("3", "Holehe (email)"),
    ("4", "WhatsApp OSINT"),
    ("5", "Telegram OSINT"),
    ("6", "TikTok OSINT"),
    ("7", "Web Downloader (HTTrack)"),
    ("8", "Info de Telefono"),
    ("9", "PhoneInfoga"),
    ("10", "User Scanner (Email / Usuario)"),
    ("11", "Ignorant (Telefono en IG/Snap/Amazon)"),
    ("12", "Pivote Correo -> Usuario (+ Gravatar)"),
    ("13", "Imagen de Perfil + Busqueda Inversa"),
    ("14", "WHOIS / Reconocimiento de Dominio"),
    ("15", "ExifTool (Metadatos de Archivos / Fotos)"),
    ("16", "theHarvester (OSINT de Dominio)"),
    ("17", "IP Geolocation / Recon"),
    ("18", "Salir"),
]


def print_menu():
    print("=" * 55)
    for key, label in MENU_OPTIONS:
        print(f"{key}. {label}")
    print("=" * 55)


def text_menu():
    print(f"\nCazadorRecon v{VERSION} | Kit OSINT\n")
    while True:
        print_menu()
        choice = input("\nOpcion (1-18): ").strip()

        if choice == "1":
            username_search("sherlock", input("Username: "))
        elif choice == "2":
            username_search("maigret", input("Username: "))
        elif choice == "3":
            holehe_lookup(input("Email: "))
        elif choice == "4":
            whatsapp_osint()
        elif choice == "5":
            telegram_osint()
        elif choice == "6":
            tiktok_osint()
        elif choice == "7":
            web_downloader()
        elif choice == "8":
            # Primero la clave de Veriphone (si hace falta), despues el telefono.
            vp_key = resolve_veriphone_key_for_run()
            phone_lookup(input("Telefono (ej. +12025550123 o 12025550123): "), veriphone_api_key=vp_key)
        elif choice == "9":
            vp_key = resolve_veriphone_key_for_run()
            run_phoneinfoga(veriphone_api_key=vp_key)
        elif choice == "10":
            user_scanner_menu()
        elif choice == "11":
            ignorant_lookup(input("Telefono (ej. +12025550123 o 12025550123): "))
        elif choice == "12":
            email_pivot(input("Email: "), interactive=True)
        elif choice == "13":
            image_recon_menu()
        elif choice == "14":
            whois_lookup(input("Dominio (ej. example.com): "))
        elif choice == "15":
            exif_lookup(input("Ruta del archivo o foto: "), interactive=True)
        elif choice == "16":
            harvester_lookup(input("Dominio (ej. example.com): "),
                             input(f"Fuentes [Enter = {HARVESTER_DEFAULT_SOURCES}]: ").strip() or None)
        elif choice == "17":
            ip_lookup(input("IP o dominio (ej. 8.8.8.8 o example.com): "))
        elif choice == "18":
            print("Finalizado.")
            return 0
        else:
            print("[!] Opcion no valida. Elige un numero del 1 al 18.")
        print()


# ---------------------------------------------------------------------------
# Reporte PDF de Sherlock (PDF 1.4 generado solo con la biblioteca estandar)
# ---------------------------------------------------------------------------

PDF_PAGE_W = 612.0
PDF_PAGE_H = 792.0
PDF_MARGIN = 48.0
PDF_FOOTER_Y = 30.0
PDF_BOTTOM = 52.0  # limite inferior del contenido (encima del pie de pagina)

AUTO_OPEN = True  # se desactiva con --no-open

# Anchos de Helvetica / Helvetica-Bold (unidades por 1000) para ASCII 32..126.
_HELV_W = (
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
)
_HELV_BOLD_W = (
    278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611,
    975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556,
    333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611,
    611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584,
)

_PDF_TRANSLIT = {
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-",
    "\u2026": "...", "\u2022": "*", "\u00a0": " ", "\u20ac": "EUR", "\t": "    ",
}


def pdf_safe_text(value):
    """Convierte texto a una cadena segura para fuentes PDF estandar (WinAnsi/Latin-1)."""
    import unicodedata

    text = unicodedata.normalize("NFC", str(value if value is not None else ""))
    out = []
    for ch in text:
        if ch in _PDF_TRANSLIT:
            out.append(_PDF_TRANSLIT[ch])
            continue
        code = ord(ch)
        if 32 <= code < 127 or 160 <= code <= 255:
            out.append(ch)
            continue
        if code < 32 or code == 127:
            continue
        decomposed = unicodedata.normalize("NFKD", ch)
        base = "".join(c for c in decomposed if not unicodedata.combining(c))
        base = "".join(c for c in base if 32 <= ord(c) < 127 or 160 <= ord(c) <= 255)
        out.append(base if base else "?")
    return "".join(out)


def _pdf_escape(text):
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def pdf_text_width(text, size, bold=False):
    """Ancho aproximado (pt) de un texto ya saneado en Helvetica."""
    import unicodedata

    table = _HELV_BOLD_W if bold else _HELV_W
    total = 0
    for ch in text:
        code = ord(ch)
        if 32 <= code <= 126:
            total += table[code - 32]
            continue
        base = "".join(c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c))
        if len(base) == 1 and 32 <= ord(base) <= 126:
            total += table[ord(base) - 32]
        else:
            total += 556
    return total * size / 1000.0


def _wrap_text(text, size, max_width, bold=False):
    """Parte un texto en lineas que caben en max_width (corta palabras largas)."""
    if not text:
        return [""]
    lines = []
    current = ""
    for ch in text:
        if pdf_text_width(current + ch, size, bold) <= max_width or not current:
            current += ch
        else:
            # Preferir cortar en el ultimo separador para URLs largas.
            cut = max(current.rfind("/"), current.rfind("-"), current.rfind("_"), current.rfind("."))
            if cut >= len(current) // 2:
                lines.append(current[:cut + 1])
                current = current[cut + 1:] + ch
            else:
                lines.append(current)
                current = ch
    lines.append(current)
    return lines


def _pdf_num(value):
    return f"{value:.2f}".rstrip("0").rstrip(".")


class _PdfDoc:
    """Documento PDF minimo: paginas, texto, rectangulos y anotaciones de enlace."""

    def __init__(self):
        self.pages = []  # lista de dicts {"ops": [...], "annots": [...]}
        self.new_page()

    def new_page(self):
        self.pages.append({"ops": [], "annots": []})
        return len(self.pages) - 1

    @property
    def page(self):
        return self.pages[-1]

    def rect(self, x, y, w, h, color, page=None):
        ops = self.pages[page]["ops"] if page is not None else self.page["ops"]
        ops.append(f"{_pdf_num(color[0])} {_pdf_num(color[1])} {_pdf_num(color[2])} rg "
                   f"{_pdf_num(x)} {_pdf_num(y)} {_pdf_num(w)} {_pdf_num(h)} re f")

    def line(self, x1, y1, x2, y2, color, width=0.6, page=None):
        ops = self.pages[page]["ops"] if page is not None else self.page["ops"]
        ops.append(f"{_pdf_num(color[0])} {_pdf_num(color[1])} {_pdf_num(color[2])} RG "
                   f"{_pdf_num(width)} w {_pdf_num(x1)} {_pdf_num(y1)} m {_pdf_num(x2)} {_pdf_num(y2)} l S")

    def text(self, x, y, text, size=10, bold=False, color=(0, 0, 0), page=None):
        safe = pdf_safe_text(text)
        font = "/F2" if bold else "/F1"
        data = _pdf_escape(safe).encode("latin-1", errors="replace").decode("latin-1")
        ops = self.pages[page]["ops"] if page is not None else self.page["ops"]
        ops.append(f"BT {font} {_pdf_num(size)} Tf {_pdf_num(color[0])} {_pdf_num(color[1])} "
                   f"{_pdf_num(color[2])} rg {_pdf_num(x)} {_pdf_num(y)} Td ({data}) Tj ET")

    def link(self, rect, uri, page=None):
        target = self.pages[page] if page is not None else self.page
        target["annots"].append((rect, uri))

    @staticmethod
    def _uri_string(uri):
        raw = str(uri).encode("utf-8", errors="replace")
        out = []
        for b in raw:
            ch = chr(b)
            if ch in "\\()":
                out.append("\\" + ch)
            elif b < 33 or b > 126:
                out.append(f"\\{b:03o}")
            else:
                out.append(ch)
        return "".join(out)

    def build(self, title=None):
        objects = []  # bytes por objeto (indice 0 = objeto 1)

        def add(obj_bytes):
            objects.append(obj_bytes)
            return len(objects)

        catalog_id = add(b"")  # reservado
        pages_id = add(b"")
        font1 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        font2 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
        info_id = add(b"<< /Producer (CazadorRecon v" + VERSION.encode("ascii") + b") /Title ("
                      + _pdf_escape(pdf_safe_text(title or "CazadorRecon")).encode("latin-1", "replace") + b") >>")

        page_ids = []
        for pg in self.pages:
            stream = ("\n".join(pg["ops"]) + "\n").encode("latin-1", errors="replace")
            content_id = add(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"endstream")
            annot_ids = []
            for (x1, y1, x2, y2), uri in pg["annots"]:
                rect = " ".join(_pdf_num(v) for v in (x1, y1, x2, y2))
                annot = (f"<< /Type /Annot /Subtype /Link /Rect [{rect}] /Border [0 0 0] "
                         f"/A << /S /URI /URI ({self._uri_string(uri)}) >> >>")
                annot_ids.append(add(annot.encode("latin-1", errors="replace")))
            annots = ""
            if annot_ids:
                annots = " /Annots [" + " ".join(f"{i} 0 R" for i in annot_ids) + "]"
            page_obj = (f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {_pdf_num(PDF_PAGE_W)} "
                        f"{_pdf_num(PDF_PAGE_H)}] /Resources << /Font << /F1 {font1} 0 R /F2 {font2} 0 R >> >> "
                        f"/Contents {content_id} 0 R{annots} >>")
            page_ids.append(add(page_obj.encode("latin-1")))

        objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode()
        kids = " ".join(f"{i} 0 R" for i in page_ids)
        objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode()

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for idx, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out += f"{idx} 0 obj\n".encode() + body + b"\nendobj\n"
        xref_pos = len(out)
        out += f"xref\n0 {len(objects) + 1}\n".encode()
        out += b"0000000000 65535 f \n"
        for off in offsets:
            out += f"{off:010d} 00000 n \n".encode()
        out += (f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R /Info {info_id} 0 R >>\n"
                f"startxref\n{xref_pos}\n%%EOF\n").encode()
        return bytes(out)


_SHERLOCK_SUMMARY = re.compile(r"^Total Websites Username Detected On\s*:", re.IGNORECASE)


def parse_sherlock_output(text):
    """Extrae las URLs encontradas del .txt de Sherlock (ignora la linea de resumen final)."""
    urls = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or _SHERLOCK_SUMMARY.match(line):
            continue
        if line.lower().startswith(("http://", "https://")):
            urls.append(line)
    return urls


def write_results_pdf(path, username, urls, generated_at=None):
    """
    Genera un PDF 1.4 (sin dependencias externas) con los resultados de Sherlock.
    Cada URL http(s) es un enlace clicable. Devuelve la ruta escrita.
    """
    path = Path(path)
    urls = [str(u).strip() for u in (urls or []) if str(u).strip()]
    generated_at = generated_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    username = str(username)
    doc = _PdfDoc()
    dark = (0.10, 0.14, 0.20)
    accent = (0.85, 0.45, 0.10)
    gray = (0.40, 0.40, 0.40)
    link_color = (0.05, 0.30, 0.70)
    left = PDF_MARGIN
    right = PDF_PAGE_W - PDF_MARGIN
    usable = right - left

    def header_first():
        top = PDF_PAGE_H
        doc.rect(0, top - 78, PDF_PAGE_W, 78, dark)
        doc.rect(0, top - 82, PDF_PAGE_W, 4, accent)
        doc.text(left, top - 36, f"CazadorRecon v{VERSION} - Reporte Sherlock", 18, bold=True, color=(1, 1, 1))
        doc.text(left, top - 60, f"Username: {username}", 12, color=(0.92, 0.92, 0.92))
        y = top - 104
        doc.text(left, y, f"Fecha: {generated_at}", 10, color=gray)
        total_txt = f"Sitios encontrados: {len(urls)}"
        doc.text(right - pdf_text_width(total_txt, 10, True), y, total_txt, 10, bold=True)
        y -= 10
        doc.line(left, y, right, y, accent, 1.0)
        return y - 22

    def header_next(page_index):
        top = PDF_PAGE_H
        doc.rect(0, top - 34, PDF_PAGE_W, 34, dark)
        doc.rect(0, top - 37, PDF_PAGE_W, 3, accent)
        title = pdf_safe_text(f"CazadorRecon v{VERSION} - Reporte Sherlock - {username}")
        doc.text(left, top - 22, title, 11, bold=True, color=(1, 1, 1))
        return top - 37 - 24

    y = header_first()
    size = 10
    line_h = 14

    if not urls:
        doc.text(left, y, "No se encontraron perfiles publicos para este usuario.", 11)
    for idx, url in enumerate(urls, start=1):
        prefix = f"{idx}. "
        prefix_w = pdf_text_width(prefix, size)
        safe_url = pdf_safe_text(url)
        parts = _wrap_text(safe_url, size, usable - prefix_w)
        is_link = url.lower().startswith(("http://", "https://"))
        for part_i, part in enumerate(parts):
            if y < PDF_BOTTOM:
                doc.new_page()
                y = header_next(len(doc.pages) - 1)
            if part_i == 0:
                doc.text(left, y, prefix, size, color=gray)
            x = left + prefix_w
            doc.text(x, y, part, size, color=link_color if is_link else (0, 0, 0))
            w = pdf_text_width(part, size)
            if is_link:
                doc.line(x, y - 1.5, x + w, y - 1.5, link_color, 0.4)
                doc.link((x, y - 3, x + w, y + size), url)
            y -= line_h
        y -= 2

    total_pages = len(doc.pages)
    for i in range(total_pages):
        doc.line(left, PDF_FOOTER_Y + 12, right, PDF_FOOTER_Y + 12, (0.75, 0.75, 0.75), 0.5, page=i)
        doc.text(left, PDF_FOOTER_Y, f"CazadorRecon v{VERSION}", 8, color=gray, page=i)
        label = f"Pagina {i + 1} de {total_pages}"
        doc.text(right - pdf_text_width(label, 8), PDF_FOOTER_Y, label, 8, color=gray, page=i)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(doc.build(title=f"CazadorRecon v{VERSION} - Reporte Sherlock - {username}"))
    return path


def find_sherlock_txt(out_dir, username, started_at=None):
    """Localiza el .txt que Sherlock escribio para el username."""
    out_dir = Path(out_dir)
    candidates = [out_dir / f"{username}.txt", out_dir / f"{sanitize_filename(username, 'sherlock')}.txt"]
    for cand in candidates:
        try:
            resolved = cand.resolve()
            if out_dir.resolve() in resolved.parents and cand.is_file():
                return cand
        except (OSError, ValueError):
            continue
    # Respaldo: el .txt mas reciente creado durante esta ejecucion.
    try:
        txts = [p for p in out_dir.glob("*.txt") if p.is_file()]
    except OSError:
        return None
    if started_at is None:
        return None
    txts = [p for p in txts if p.stat().st_mtime >= started_at - 1]
    # Solo si hay exactamente un candidato; si no, no adivinamos.
    if len(txts) == 1:
        return txts[0]
    return None


def _auto_open_allowed():
    if not AUTO_OPEN:
        return False
    if (os.environ.get("CAZADOR_NO_OPEN") or "").strip().lower() not in ("", "0", "false", "no", "off"):
        return False
    try:
        return bool(sys.stdout.isatty())
    except (AttributeError, ValueError, OSError):
        return False


def _is_android_or_nethunter():
    if os.environ.get("TERMUX_VERSION") or "com.termux" in (os.environ.get("PREFIX") or ""):
        return True
    if os.environ.get("KALI_NETHUNTER") or Path("/data/data/com.termux").exists():
        return True
    try:
        return "android" in os.uname().release.lower()
    except (AttributeError, OSError):
        return False


def open_file_default(path):
    """
    Abre un archivo con el visor por defecto sin bloquear y sin shell.
    Devuelve el nombre del abridor usado, o None si no se pudo/no hay visor.
    """
    import platform

    path = Path(path)
    opener = None
    name = None
    termux_open = shutil.which("termux-open")
    if termux_open:
        opener, name = termux_open, "termux-open"
    else:
        xdg = shutil.which("xdg-open")
        system = platform.system()
        if xdg and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            opener, name = xdg, "xdg-open"
        elif system == "Darwin" and shutil.which("open"):
            opener, name = shutil.which("open"), "open"
        elif system == "Windows" and hasattr(os, "startfile"):
            try:
                os.startfile(str(path))  # noqa: S606 - API de Windows, sin shell
                return "startfile"
            except OSError as e:
                print(f"[!] No se pudo abrir el PDF: {e}")
                return None
    if not opener:
        print(f"[i] No hay visor disponible para abrir el PDF automaticamente. Abrelo manualmente: {path}")
        if _is_android_or_nethunter():
            print(f"    En Android puedes abrirlo desde Termux con: termux-open \"{path}\"")
            print(f"    o copiarlo a Descargas: cp \"{path}\" /sdcard/Download/")
        return None
    try:
        subprocess.Popen([opener, str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        print(f"[!] No se pudo abrir el PDF con {name}: {e}")
        return None
    return name


def export_sherlock_pdf(username, out_dir, started_at=None):
    """Genera cazador-resultados/sherlock_<username>_<fecha>.pdf a partir del .txt de Sherlock y lo abre si se permite."""
    out_dir = Path(out_dir)
    txt = find_sherlock_txt(out_dir, username, started_at)
    if txt is None:
        print(f"[!] No se encontro el archivo de resultados de Sherlock en {out_dir}; no se genero el PDF.")
        return None
    try:
        text = txt.read_text(encoding="utf-8", errors="replace")
        urls = parse_sherlock_output(text)
        pdf_path = pdf_output_path("sherlock", txt.stem)
        write_results_pdf(pdf_path, username, urls)
    except (OSError, ValueError) as e:
        print(f"[!] No se pudo generar el reporte PDF: {e}")
        return None
    print(f"[OK] Reporte PDF guardado en: {pdf_path} ({len(urls)} sitio(s))")
    if _auto_open_allowed():
        opener = open_file_default(pdf_path)
        if opener:
            print(f"[+] Abriendo PDF con {opener}...")
    return pdf_path


# ---------------------------------------------------------------------------
# Reporte PDF de Holehe (reutiliza el mismo generador PDF 1.4 sin dependencias)
# ---------------------------------------------------------------------------

_ANSI_ESCAPE = re.compile(
    r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])"
)
# Linea de resultado: [+], [-] o [x] al inicio (se tolera espacio dentro de los corchetes).
_HOLEHE_RESULT = re.compile(r"^\[\s*([+\-xX✓✗])\s*\]\s*(.*)$")
_HOLEHE_LEGEND = re.compile(r"email\s+used|email\s+not\s+used|rate\s*limit", re.IGNORECASE)
_HOLEHE_CHECKED = re.compile(r"(\d+)\s+websites?\s+checked", re.IGNORECASE)
# Nombre de dominio real: etiquetas alfanumericas (guiones internos) y TLD alfabetico o punycode.
_DOMAIN_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_DOMAIN_RE = re.compile(
    rf"^(?:{_DOMAIN_LABEL}\.)+(?:[a-z]{{2,63}}|xn--[a-z0-9-]{{2,59}})$", re.IGNORECASE
)


def strip_ansi(text):
    """Quita secuencias de escape ANSI (colores, borrado de pantalla, etc.)."""
    return _ANSI_ESCAPE.sub("", text or "")


def is_domain_name(value):
    """True si value parece un nombre de dominio real (p. ej. twitter.com)."""
    value = (value or "").strip().rstrip(".")
    if not value or len(value) > 253:
        return False
    try:
        ascii_value = value.encode("idna").decode("ascii")
    except (UnicodeError, ValueError):
        return False
    return bool(_DOMAIN_RE.match(ascii_value))


def domain_url(value):
    """Devuelve https://<dominio> solo si value es un dominio real; si no, None."""
    if not is_domain_name(value):
        return None
    value = value.strip().rstrip(".")
    try:
        host = value.encode("idna").decode("ascii").lower()
    except (UnicodeError, ValueError):
        return None
    return f"https://{host}"


def parse_holehe_output(text):
    """
    Analiza la salida guardada de holehe 1.61 (--no-clear --no-color).
    Devuelve dict con listas "found" ([{site, detail}]), "not_found", "errors"
    (nombres de sitio) y "checked" (int de 'N websites checked' o None).
    Tolera codigos ANSI, \r de la barra de progreso, espacios extra y lineas faltantes.
    """
    text = strip_ansi(text or "").replace("\r\n", "\n").replace("\r", "\n")
    found, not_found, errors = [], [], []
    checked = None
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        m_checked = _HOLEHE_CHECKED.search(line)
        if m_checked and checked is None:
            try:
                checked = int(m_checked.group(1))
            except ValueError:
                checked = None
            continue
        m = _HOLEHE_RESULT.match(line)
        if not m:
            continue
        mark, rest = m.group(1), m.group(2).strip()
        if not rest or _HOLEHE_LEGEND.search(rest):
            continue  # leyenda final: "[+] Email used, [-] Email not used, [x] Rate limit"
        parts = rest.split(None, 1)
        site = parts[0].strip().rstrip(",;")
        detail = parts[1].strip() if len(parts) > 1 else ""
        if not site:
            continue
        if mark in "+✓":
            found.append({"site": site, "detail": detail})
        elif mark == "-":
            not_found.append(site)
        else:
            errors.append(site)
    return {"found": found, "not_found": not_found, "errors": errors, "checked": checked}


def write_holehe_pdf(path, email, results, generated_at=None):
    """
    Genera un PDF 1.4 (sin dependencias externas) con los resultados de Holehe.
    Los dominios reales se escriben como enlaces clicables https://<dominio>.
    """
    path = Path(path)
    results = results or {}
    found = list(results.get("found") or [])
    not_found = list(results.get("not_found") or [])
    errors = list(results.get("errors") or [])
    checked = results.get("checked")
    total_lines = len(found) + len(not_found) + len(errors)
    if not isinstance(checked, int) or checked < total_lines:
        checked = total_lines
    generated_at = generated_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    email = str(email or "")

    doc = _PdfDoc()
    dark = (0.10, 0.14, 0.20)
    accent = (0.85, 0.45, 0.10)
    gray = (0.40, 0.40, 0.40)
    link_color = (0.05, 0.30, 0.70)
    green = (0.05, 0.45, 0.18)
    red = (0.70, 0.15, 0.10)
    left = PDF_MARGIN
    right = PDF_PAGE_W - PDF_MARGIN
    usable = right - left

    def header_first():
        top = PDF_PAGE_H
        doc.rect(0, top - 78, PDF_PAGE_W, 78, dark)
        doc.rect(0, top - 82, PDF_PAGE_W, 4, accent)
        doc.text(left, top - 36, f"CazadorRecon v{VERSION} - Reporte Holehe", 18, bold=True, color=(1, 1, 1))
        email_txt = _wrap_text(pdf_safe_text(f"Email: {email}"), 12, usable)[0]
        doc.text(left, top - 60, email_txt, 12, color=(0.92, 0.92, 0.92))
        y = top - 104
        doc.text(left, y, f"Fecha: {generated_at}", 10, color=gray)
        y -= 18
        counts = [
            (f"Encontradas [+]: {len(found)}", green),
            (f"No encontradas [-]: {len(not_found)}", (0, 0, 0)),
            (f"Limite o error [x]: {len(errors)}", red if errors else (0, 0, 0)),
            (f"Total revisados: {checked}", (0, 0, 0)),
        ]
        x = left
        for label, color in counts:
            doc.text(x, y, label, 10, bold=True, color=color)
            x += pdf_text_width(label, 10, True) + 22
        y -= 10
        doc.line(left, y, right, y, accent, 1.0)
        return y - 24

    def header_next(page_index):
        top = PDF_PAGE_H
        doc.rect(0, top - 34, PDF_PAGE_W, 34, dark)
        doc.rect(0, top - 37, PDF_PAGE_W, 3, accent)
        title = _wrap_text(pdf_safe_text(f"CazadorRecon v{VERSION} - Reporte Holehe - {email}"), 11, usable, True)[0]
        doc.text(left, top - 22, title, 11, bold=True, color=(1, 1, 1))
        return top - 37 - 24

    def ensure(y, need):
        if y - need < PDF_BOTTOM:
            doc.new_page()
            return header_next(len(doc.pages) - 1)
        return y

    def section(y, title, color):
        y = ensure(y, 40)
        doc.text(left, y, title, 12, bold=True, color=color)
        y -= 5
        doc.line(left, y, right, y, color, 0.6)
        return y - 16

    def site_text(doc_, x, y, site, size, color_plain=(0, 0, 0)):
        """Escribe un sitio; lo enlaza solo si es un dominio real. Devuelve el ancho."""
        safe = pdf_safe_text(site)
        uri = domain_url(site)
        w = pdf_text_width(safe, size)
        doc_.text(x, y, safe, size, color=link_color if uri else color_plain)
        if uri:
            doc_.line(x, y - 1.5, x + w, y - 1.5, link_color, 0.4)
            doc_.link((x, y - 3, x + w, y + size), uri)
        return w

    def site_list(y, entries, size=10):
        line_h = size + 4
        for idx, entry in enumerate(entries, start=1):
            site = entry["site"] if isinstance(entry, dict) else str(entry)
            detail = entry.get("detail", "") if isinstance(entry, dict) else ""
            prefix = f"{idx}. "
            prefix_w = pdf_text_width(prefix, size)
            text = site + (f"   {detail}" if detail else "")
            parts = _wrap_text(pdf_safe_text(text), size, usable - prefix_w)
            for part_i, part in enumerate(parts):
                y = ensure(y, line_h)
                if part_i == 0:
                    doc.text(left, y, prefix, size, color=gray)
                    x = left + prefix_w
                    safe_site = pdf_safe_text(site)
                    if part == safe_site or part.startswith(safe_site + " "):
                        site_text(doc, x, y, site, size)
                        rest = part[len(safe_site):]
                        if rest:
                            doc.text(x + pdf_text_width(safe_site, size), y, rest, size, color=gray)
                    else:
                        # El dominio se partio en varias lineas: se escribe sin enlace.
                        doc.text(x, y, part, size)
                else:
                    doc.text(left + prefix_w, y, part, size, color=gray)
                y -= line_h
            y -= 2
        return y

    def compact_columns(y, sites, size=8):
        """Lista compacta en varias columnas; enlaza solo dominios reales."""
        line_h = size + 4
        longest = max(pdf_text_width(pdf_safe_text(s), size) for s in sites)
        cols = 4
        while cols > 1 and longest + 6 > usable / cols:
            cols -= 1
        col_w = usable / cols
        rows = (len(sites) + cols - 1) // cols
        # Orden por columnas (de arriba abajo) para leer alfabeticamente.
        for row in range(rows):
            tall = 1
            cells = []
            for col in range(cols):
                i = col * rows + row
                if i < len(sites):
                    parts = _wrap_text(pdf_safe_text(sites[i]), size, col_w - 6)
                    tall = max(tall, len(parts))
                    cells.append((col, sites[i], parts))
            y = ensure(y, line_h * tall)
            for col, site, parts in cells:
                x = left + col * col_w
                if len(parts) == 1:
                    site_text(doc, x, y, site, size, color_plain=gray)
                else:
                    for k, part in enumerate(parts):
                        doc.text(x, y - k * line_h, part, size, color=gray)
            y -= line_h * tall
        return y

    y = header_first()

    y = section(y, f"Sitios encontrados [+] ({len(found)})", green)
    if found:
        y = site_list(y, found)
    else:
        y = ensure(y, 16)
        doc.text(left, y, "No se encontraron cuentas registradas con este email.", 10)
        y -= 14
    y -= 12

    if errors:
        y = section(y, f"Limite de intentos o error [x] ({len(errors)})", red)
        y = site_list(y, errors, size=9)
        y = ensure(y, 12)
        doc.text(left, y, "Estos sitios no pudieron comprobarse (limite de peticiones o error); el resultado es desconocido.",
                 8, color=gray)
        y -= 14
        y -= 12

    y = section(y, f"Sitios no encontrados [-] ({len(not_found)})", gray)
    if not_found:
        y = compact_columns(y, not_found)
    else:
        y = ensure(y, 14)
        doc.text(left, y, "(ninguno)", 9, color=gray)
        y -= 12

    total_pages = len(doc.pages)
    for i in range(total_pages):
        doc.line(left, PDF_FOOTER_Y + 12, right, PDF_FOOTER_Y + 12, (0.75, 0.75, 0.75), 0.5, page=i)
        doc.text(left, PDF_FOOTER_Y, f"CazadorRecon v{VERSION}", 8, color=gray, page=i)
        label = f"Pagina {i + 1} de {total_pages}"
        doc.text(right - pdf_text_width(label, 8), PDF_FOOTER_Y, label, 8, color=gray, page=i)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(doc.build(title=f"CazadorRecon v{VERSION} - Reporte Holehe - {email}"))
    return path


def export_holehe_pdf(txt_path, email, open_pdf=True):
    """Genera el PDF de Holehe en cazador-resultados/ y lo abre si se permite. Nunca lanza errores."""
    try:
        txt_path = Path(txt_path)
        text = txt_path.read_text(encoding="utf-8", errors="replace")
        results = parse_holehe_output(text)
        pdf_path = pdf_output_path("holehe", txt_path.stem)
        write_holehe_pdf(pdf_path, email, results)
    except Exception as e:  # el .txt ya esta guardado; el PDF nunca debe romper la ejecucion
        print(f"[!] No se pudo generar el PDF de Holehe: {e}. El archivo .txt se conserva.")
        return None
    print(f"[+] PDF guardado en: {pdf_path} ({len(results['found'])} sitio(s) encontrado(s))")
    if open_pdf and _auto_open_allowed():
        try:
            opener = open_file_default(pdf_path)
        except Exception as e:
            print(f"[!] No se pudo abrir el PDF: {e}")
            opener = None
        if opener:
            print(f"[+] Abriendo PDF con {opener}...")
    return pdf_path

# ---------------------------------------------------------------------------
# Validacion de correo y usuario (compartida por User Scanner y el pivote)
# ---------------------------------------------------------------------------

# Correo: parte local ASCII habitual, '@' y dominio con al menos un punto y TLD alfabetico.
_EMAIL_LOCAL_RE = re.compile(r"^[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~.-]{1,64}$")
_EMAIL_DOMAIN_RE = re.compile(
    r"^(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$"
)
# Usuario: letras, numeros, punto, guion y guion bajo (1-64). Nunca empieza con '-'.
USERNAME_RE = re.compile(r"^[A-Za-z0-9._][A-Za-z0-9._-]{0,63}$")


def normalize_email_arg(email):
    """Devuelve el correo limpio si es valido, o None (rechaza opciones, espacios y caracteres de shell)."""
    raw = (email or "").strip()
    if not raw or len(raw) > 254 or raw.startswith("-") or raw.count("@") != 1:
        return None
    local, domain = raw.split("@", 1)
    if not _EMAIL_LOCAL_RE.match(local) or local.startswith(".") or local.endswith(".") or ".." in local:
        return None
    if not _EMAIL_DOMAIN_RE.match(domain):
        return None
    return raw


def normalize_username_arg(username):
    """Devuelve el usuario limpio (sin '@' inicial) si es valido, o None."""
    raw = (username or "").strip()
    if raw.startswith("@"):
        raw = raw[1:].strip()
    if not raw or not USERNAME_RE.match(raw):
        return None
    return raw


def safe_http_url(value):
    """Devuelve la URL si es http(s) sin espacios ni caracteres de control; si no, None."""
    value = str(value or "").strip()
    if not re.match(r"^https?://[^\s]+$", value, re.IGNORECASE):
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in value) or any(c in value for c in "\"'<>"):
        return None
    return value


def _url_host(url):
    m = re.match(r"^https?://([^/?#:]+)", url or "", re.IGNORECASE)
    return m.group(1).lower() if m else ""


# ---------------------------------------------------------------------------
# User Scanner (user-scanner: correo y usuario)
# ---------------------------------------------------------------------------

TOOLS["user-scanner"] = "pip install user-scanner"
PIP_PACKAGES["user-scanner"] = "user-scanner"

USER_SCANNER_TIMEOUT = 900  # segundos; el escaneo de usuario revisa ~2500 sitios

_US_FOUND = {"found", "registered"}
_US_NOT_FOUND = {"not found", "not registered"}
_US_SKIPPED = {"skipped"}
# Linea de resultado en pantalla: [✔] Sitio [url] (objetivo): Found
_US_TEXT_RESULT = re.compile(
    r"^\s*\[\s*([✔✘!✗✓~+\-xX])\s*\]\s*(.+?)\s*(?:\[(https?://[^\]]*)\])?\s*\(([^()]*)\)\s*:\s*(.*)$"
)
_US_TEXT_DETAIL = re.compile(r"^\s*[├└]──\s*(.*)$")


def parse_user_scanner_json(data):
    """
    Clasifica la lista JSON de user-scanner 1.5.x (-f json --all).
    Devuelve dict con "found", "not_found", "errors" (incluye omitidos) como listas de
    dicts {site, url, status, reason, details, category}.
    """
    found, not_found, errors = [], [], []
    if not isinstance(data, list):
        raise ValueError("el JSON de user-scanner no es una lista")
    for item in data:
        if not isinstance(item, dict):
            continue
        status = str(item.get("status") or "").strip()
        details = []
        extra = item.get("extra")
        if isinstance(extra, dict):
            for key, value in extra.items():
                if value in (None, "", [], {}):
                    continue
                if isinstance(value, (list, tuple)):
                    value = ", ".join(str(v) for v in value)
                details.append(f"{key}: {value}")
        entry = {
            "site": str(item.get("site_name") or "?").strip(),
            "url": str(item.get("url") or "").strip(),
            "status": status,
            "reason": str(item.get("reason") or "").strip(),
            "details": details,
            "category": str(item.get("category") or "").strip(),
        }
        low = status.lower()
        if low in _US_FOUND:
            found.append(entry)
        elif low in _US_NOT_FOUND:
            not_found.append(entry)
        else:
            errors.append(entry)
    return {"found": found, "not_found": not_found, "errors": errors}


def parse_user_scanner_text(text):
    """
    Respaldo: clasifica la salida de pantalla de user-scanner (--all -v).
    Marcas: [✔] encontrado/registrado, [✘] no encontrado, [!] error, [~] omitido.
    Quita ANSI y une lineas partidas por el ancho de la terminal.
    """
    text = strip_ansi(text or "").replace("\r\n", "\n").replace("\r", "\n")
    found, not_found, errors = [], [], []
    current = None
    pending_detail = False
    open_reason = False
    raw_lines = text.split("\n")
    lines = []
    i = 0
    while i < len(raw_lines):
        line = raw_lines[i].rstrip()
        # La terminal parte lineas largas: une continuaciones de una linea de resultado.
        while (re.match(r"^\s*\[\s*[✔✘!✗✓~+\-xX]\s*\]", line)
               and not _US_TEXT_RESULT.match(line) and i + 1 < len(raw_lines)
               and raw_lines[i + 1].strip() and not re.match(r"^\s*(\[|==|[├└])", raw_lines[i + 1])):
            i += 1
            line = line.rstrip() + raw_lines[i].strip()
        lines.append(line)
        i += 1
    for line in lines:
        if not line.strip():
            pending_detail = False
            continue
        m = _US_TEXT_RESULT.match(line)
        if m:
            mark, site, url, _target, status = m.groups()
            status = status.strip()
            reason = ""
            if "(" in status:
                # "Error (motivo)"; el motivo puede seguir en la linea siguiente si la terminal lo parte.
                status, reason = status.split("(", 1)
                status = status.strip()
                reason = reason.strip()
                if reason.endswith(")") and reason.count(")") > reason.count("("):
                    reason = reason[:-1].strip()
                else:
                    open_reason = True
            else:
                open_reason = False
            current = {"site": site.strip(), "url": (url or "").strip(), "status": status,
                       "reason": reason, "details": [], "category": ""}
            low = status.lower()
            if mark in "✔✓+" or low in _US_FOUND:
                found.append(current)
            elif mark in "✘✗-" or low in _US_NOT_FOUND:
                not_found.append(current)
            else:
                errors.append(current)
            pending_detail = False
            continue
        if current is not None and open_reason:
            reason_part = line.strip()
            closed = reason_part.endswith(")") and reason_part.count(")") > reason_part.count("(")
            current["reason"] = (current["reason"] + " " + (reason_part[:-1] if closed else reason_part)).strip()
            open_reason = not closed
            continue
        if re.match(r"^\s*\[", line):
            current = None  # p. ej. "[i] Scan complete." o errores generales
            pending_detail = False
            continue
        if current is None:
            continue
        d = _US_TEXT_DETAIL.match(line)
        if d:
            current["details"].append(d.group(1).strip())
            pending_detail = True
        elif pending_detail and current["details"]:
            current["details"][-1] += line.strip()  # continuacion de una linea partida
        elif current["reason"] or current["status"].lower() == "error":
            current["reason"] = (current["reason"] + " " + line.strip()).strip()
    return {"found": found, "not_found": not_found, "errors": errors}


def _pdf_open_after(pdf_path, open_pdf):
    if open_pdf and _auto_open_allowed():
        try:
            opener = open_file_default(pdf_path)
        except Exception as e:
            print(f"[!] No se pudo abrir el PDF: {e}")
            opener = None
        if opener:
            print(f"[+] Abriendo PDF con {opener}...")


def _report_pdf_header(doc, title, subtitle, meta_lines, counts, colors):
    """Encabezado comun de los reportes nuevos. Devuelve (y, header_next)."""
    dark = (0.10, 0.14, 0.20)
    accent = (0.85, 0.45, 0.10)
    gray = (0.40, 0.40, 0.40)
    left = PDF_MARGIN
    right = PDF_PAGE_W - PDF_MARGIN
    usable = right - left
    top = PDF_PAGE_H
    doc.rect(0, top - 78, PDF_PAGE_W, 78, dark)
    doc.rect(0, top - 82, PDF_PAGE_W, 4, accent)
    doc.text(left, top - 36, title, 18, bold=True, color=(1, 1, 1))
    doc.text(left, top - 60, _wrap_text(pdf_safe_text(subtitle), 12, usable)[0], 12, color=(0.92, 0.92, 0.92))
    y = top - 104
    for line in meta_lines:
        doc.text(left, y, _wrap_text(pdf_safe_text(line), 10, usable)[0], 10, color=gray)
        y -= 16
    y -= 2
    x = left
    for label, color in counts:
        w = pdf_text_width(label, 10, True)
        if x + w > right:
            x = left
            y -= 14
        doc.text(x, y, label, 10, bold=True, color=color)
        x += w + 20
    y -= 10
    doc.line(left, y, right, y, accent, 1.0)
    y -= 24

    def header_next():
        t = PDF_PAGE_H
        doc.rect(0, t - 34, PDF_PAGE_W, 34, dark)
        doc.rect(0, t - 37, PDF_PAGE_W, 3, accent)
        doc.text(left, t - 22, _wrap_text(pdf_safe_text(f"{title} - {subtitle}"), 11, usable, True)[0],
                 11, bold=True, color=(1, 1, 1))
        return t - 37 - 24

    return y, header_next


def _report_pdf_footer(doc):
    gray = (0.40, 0.40, 0.40)
    left = PDF_MARGIN
    right = PDF_PAGE_W - PDF_MARGIN
    total_pages = len(doc.pages)
    for i in range(total_pages):
        doc.line(left, PDF_FOOTER_Y + 12, right, PDF_FOOTER_Y + 12, (0.75, 0.75, 0.75), 0.5, page=i)
        doc.text(left, PDF_FOOTER_Y, f"CazadorRecon v{VERSION}", 8, color=gray, page=i)
        label = f"Pagina {i + 1} de {total_pages}"
        doc.text(right - pdf_text_width(label, 8), PDF_FOOTER_Y, label, 8, color=gray, page=i)


def _pdf_link_text(doc, x, y, text, size, uri, link_color=(0.05, 0.30, 0.70), plain=(0, 0, 0)):
    """Escribe texto y, si uri es valida, lo convierte en enlace. Devuelve el ancho."""
    safe = pdf_safe_text(text)
    w = pdf_text_width(safe, size)
    doc.text(x, y, safe, size, color=link_color if uri else plain)
    if uri:
        doc.line(x, y - 1.5, x + w, y - 1.5, link_color, 0.4)
        doc.link((x, y - 3, x + w, y + size), uri)
    return w


class _ReportLayout:
    """Ayudas de maquetacion para los reportes PDF nuevos (secciones, listas, columnas)."""

    def __init__(self, doc, header_next):
        self.doc = doc
        self.header_next = header_next
        self.left = PDF_MARGIN
        self.right = PDF_PAGE_W - PDF_MARGIN
        self.usable = self.right - self.left
        self.gray = (0.40, 0.40, 0.40)

    def ensure(self, y, need):
        if y - need < PDF_BOTTOM:
            self.doc.new_page()
            return self.header_next()
        return y

    def section(self, y, title, color):
        y = self.ensure(y, 40)
        self.doc.text(self.left, y, title, 12, bold=True, color=color)
        y -= 5
        self.doc.line(self.left, y, self.right, y, color, 0.6)
        return y - 16

    def paragraph(self, y, text, size=9, color=None, indent=0):
        for part in _wrap_text(pdf_safe_text(text), size, self.usable - indent):
            y = self.ensure(y, size + 4)
            self.doc.text(self.left + indent, y, part, size, color=color or self.gray)
            y -= size + 4
        return y

    def link_line(self, y, label, url, size=9, indent=0):
        """'<label> <url>' con la URL como enlace si es http(s)."""
        uri = safe_http_url(url)
        prefix = f"{label} " if label else ""
        prefix_w = pdf_text_width(pdf_safe_text(prefix), size)
        parts = _wrap_text(pdf_safe_text(url), size, self.usable - indent - prefix_w)
        for i, part in enumerate(parts):
            y = self.ensure(y, size + 4)
            x = self.left + indent
            if i == 0 and prefix:
                self.doc.text(x, y, pdf_safe_text(prefix), size, color=self.gray)
            if i == 0 and len(parts) == 1:
                _pdf_link_text(self.doc, x + prefix_w, y, part, size, uri)
            else:
                self.doc.text(x + prefix_w, y, part, size, color=(0.05, 0.30, 0.70) if uri else (0, 0, 0))
                if uri:
                    w = pdf_text_width(part, size)
                    self.doc.link((x + prefix_w, y - 3, x + prefix_w + w, y + size), uri)
            y -= size + 4
        return y

    def columns(self, y, items, size=8):
        """Lista compacta en columnas; items son (texto, uri)."""
        if not items:
            return y
        line_h = size + 4
        longest = max(pdf_text_width(pdf_safe_text(t), size) for t, _ in items)
        cols = 4
        while cols > 1 and longest + 6 > self.usable / cols:
            cols -= 1
        col_w = self.usable / cols
        rows = (len(items) + cols - 1) // cols
        for row in range(rows):
            tall = 1
            cells = []
            for col in range(cols):
                i = col * rows + row
                if i < len(items):
                    parts = _wrap_text(pdf_safe_text(items[i][0]), size, col_w - 6)
                    tall = max(tall, len(parts))
                    cells.append((col, items[i], parts))
            y = self.ensure(y, line_h * tall)
            for col, (text, uri), parts in cells:
                x = self.left + col * col_w
                if len(parts) == 1:
                    _pdf_link_text(self.doc, x, y, text, size, uri, plain=self.gray)
                else:
                    for k, part in enumerate(parts):
                        self.doc.text(x, y - k * line_h, part, size, color=self.gray)
            y -= line_h * tall
        return y


def _entry_uri(entry):
    uri = safe_http_url(entry.get("url"))
    if uri:
        return uri
    return domain_url(entry.get("site", ""))


def write_user_scanner_pdf(path, target, mode, results, generated_at=None):
    """PDF 1.4 (sin dependencias) con los resultados de user-scanner."""
    path = Path(path)
    found = list(results.get("found") or [])
    not_found = list(results.get("not_found") or [])
    errors = list(results.get("errors") or [])
    total = len(found) + len(not_found) + len(errors)
    generated_at = generated_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    mode_label = "Email" if mode == "email" else "Usuario"
    green = (0.05, 0.45, 0.18)
    red = (0.70, 0.15, 0.10)
    gray = (0.40, 0.40, 0.40)

    doc = _PdfDoc()
    counts = [
        (f"Encontrados: {len(found)}", green),
        (f"No encontrados: {len(not_found)}", (0, 0, 0)),
        (f"Error u omitidos: {len(errors)}", red if errors else (0, 0, 0)),
        (f"Total: {total}", (0, 0, 0)),
    ]
    y, header_next = _report_pdf_header(
        doc, f"CazadorRecon v{VERSION} - Reporte User Scanner", f"{mode_label}: {target}",
        [f"Fecha: {generated_at}", "Herramienta: user-scanner (los sitios 'loud', que pueden avisar al objetivo, se omiten)"],
        counts, None)
    lay = _ReportLayout(doc, header_next)

    def entries(y, items, size=10, show_reason=False):
        line_h = size + 4
        for idx, e in enumerate(items, start=1):
            prefix = f"{idx}. "
            pw = pdf_text_width(prefix, size)
            y = lay.ensure(y, line_h)
            doc.text(lay.left, y, prefix, size, color=gray)
            x = lay.left + pw
            uri = _entry_uri(e)
            label = e["site"]
            host = _url_host(uri) if uri else ""
            w = _pdf_link_text(doc, x, y, label, size, uri)
            tail = []
            if uri and host and host.replace("www.", "") not in label.lower().replace(" ", ""):
                tail.append(host)
            if e.get("status"):
                tail.append(e["status"])
            if show_reason and e.get("reason"):
                tail.append(e["reason"])
            if tail:
                rest = "   " + " | ".join(tail)
                doc.text(x + w, y, _wrap_text(pdf_safe_text(rest), size, max(lay.right - x - w, 40))[0],
                         size, color=gray)
            y -= line_h
            for d in e.get("details") or []:
                durl = safe_http_url(d.split(": ", 1)[1]) if ": " in d else None
                if durl:
                    key = d.split(": ", 1)[0]
                    y = lay.link_line(y, f"    {key}:", durl, size=8, indent=pw)
                else:
                    y = lay.paragraph(y, d, size=8, indent=pw + 10)
            y -= 2
        return y

    y = lay.section(y, f"Sitios encontrados ({len(found)})", green)
    if found:
        y = entries(y, found)
    else:
        y = lay.paragraph(y, "No se encontraron cuentas registradas.", size=10, color=(0, 0, 0))
    y -= 12

    if errors:
        y = lay.section(y, f"Error, limite u omitidos ({len(errors)})", red)
        y = entries(y, errors, size=9, show_reason=True)
        y = lay.paragraph(y, "Estos sitios no pudieron comprobarse (bloqueo, limite de peticiones, error) "
                             "o se omitieron; el resultado es desconocido.")
        y -= 12

    y = lay.section(y, f"Sitios no encontrados ({len(not_found)})", gray)
    if not_found:
        y = lay.columns(y, [(e["site"], _entry_uri(e)) for e in not_found])
    else:
        y = lay.paragraph(y, "(ninguno)")

    _report_pdf_footer(doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(doc.build(title=f"CazadorRecon v{VERSION} - Reporte User Scanner - {target}"))
    return path


def user_scanner_lookup(target, mode="email", open_pdf=True, want_pdf=None):
    """
    User Scanner: busca un correo (mode="email") o un usuario (mode="username").
    Guarda results/user_scanner/<objetivo>_<modo>_<fecha>.txt (+ .json crudo) y el PDF.
    """
    import json

    if mode not in ("email", "username"):
        print(f"[!] Modo no valido para user-scanner: {mode}")
        return False
    if mode == "email":
        clean = normalize_email_arg(target)
        if clean is None:
            print(f"[!] Correo no valido: '{_clean_text((target or '').strip(), 60)}'. Ejemplo: user@example.com")
            return False
    else:
        clean = normalize_username_arg(target)
        if clean is None:
            print(f"[!] Usuario no valido: '{_clean_text((target or '').strip(), 60)}'. "
                  "Usa letras, numeros, punto, guion o guion bajo.")
            return False

    binary = ensure_tool("user-scanner")
    if not binary:
        return False
    out_dir = ensure_results_dir("user_scanner")
    stem = f"{sanitize_filename(clean, mode)}_{mode}_{timestamp()}"
    json_path = out_dir / f"{stem}.json"
    flag = "-e" if mode == "email" else "-u"
    cmd = [binary, flag, clean, "--all", "-v", "-f", "json", "-o", str(json_path)]
    want = ask_want_pdf(want_pdf)
    print(f"\n[+] Ejecutando user-scanner ({'email' if mode == 'email' else 'usuario'}) para: {clean}", flush=True)
    print("[i] Puede tardar varios minutos. Los sitios 'loud' (que pueden avisar al objetivo) se omiten.", flush=True)
    try:
        # stdin cerrado: evita que la comprobacion de actualizaciones o los avisos 'loud' pidan respuesta.
        result = subprocess.run(cmd, check=False, cwd=str(out_dir), capture_output=True, text=True,
                                encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                                timeout=USER_SCANNER_TIMEOUT)
    except subprocess.TimeoutExpired:
        print(f"[!] user-scanner supero el tiempo maximo ({USER_SCANNER_TIMEOUT} s).")
        return False
    except OSError as e:
        print(f"[!] No se pudo ejecutar user-scanner: {e}")
        return False
    output = strip_ansi((result.stdout or "") + (result.stderr or ""))
    if output:
        print(output, end="" if output.endswith("\n") else "\n")

    results = None
    if json_path.is_file():
        try:
            results = parse_user_scanner_json(json.loads(json_path.read_text(encoding="utf-8")))
        except (OSError, ValueError) as e:
            print(f"[i] No se pudo leer el JSON de user-scanner ({e}); se analiza la salida de pantalla.")
    if results is None:
        results = parse_user_scanner_text(output)
    parsed_any = any(results[k] for k in ("found", "not_found", "errors"))
    if result.returncode != 0 and not parsed_any:
        return report_result("user-scanner", result.returncode)

    txt_path = out_dir / f"{stem}.txt"
    summary = [
        "",
        "=== Resumen CazadorRecon ===",
        f"Objetivo: {clean} ({mode})",
        f"Encontrados: {len(results['found'])}",
        f"No encontrados: {len(results['not_found'])}",
        f"Error u omitidos: {len(results['errors'])}",
        "",
        "[Encontrados]",
    ]
    for e in results["found"]:
        summary.append(f"[+] {e['site']} {e['url']}".rstrip())
        summary += [f"      {d}" for d in e["details"]]
    summary.append("[Error u omitidos]")
    for e in results["errors"]:
        summary.append(f"[!] {e['site']} {e['url']} - {e['status']}{': ' + e['reason'] if e['reason'] else ''}".rstrip())
    summary.append("[No encontrados]")
    summary.append(", ".join(e["site"] for e in results["not_found"]) or "(ninguno)")
    txt_path.write_text(output.rstrip("\n") + "\n" + "\n".join(summary) + "\n", encoding="utf-8")
    ok = report_result("user-scanner", 0, txt_path)
    if not want:
        print("\n".join(summary))
        pdf_skipped_note(txt_path)
        return ok
    try:
        pdf_path = pdf_output_path("user-scanner", txt_path.stem)
        write_user_scanner_pdf(pdf_path, clean, mode, results)
    except Exception as e:
        print(f"[!] No se pudo generar el PDF de user-scanner: {e}. El archivo .txt se conserva.")
        return ok
    print(f"[+] PDF guardado en: {pdf_path} ({len(results['found'])} sitio(s) encontrado(s))")
    _pdf_open_after(pdf_path, open_pdf)
    return ok


def user_scanner_menu():
    """Opcion 10 del menu: pregunta correo o usuario."""
    print("User Scanner: 1) Email   2) Usuario   (Enter = volver)")
    choice = input("Buscar por (1/2): ").strip()
    if choice == "1":
        return user_scanner_lookup(input("Email: "), mode="email")
    if choice == "2":
        return user_scanner_lookup(input("Username: "), mode="username")
    if choice:
        print("[!] Opcion no valida.")
    return False


# ---------------------------------------------------------------------------
# Ignorant (telefono en Amazon, Instagram y Snapchat)
# ---------------------------------------------------------------------------

TOOLS["ignorant"] = "pip install ignorant"
PIP_PACKAGES["ignorant"] = "ignorant"

_IGNORANT_RESULT = re.compile(r"^\[\s*([+\-xX])\s*\]\s*(\S+)\s*$")
_IGNORANT_LEGEND = re.compile(r"phone\s+number\s+used|phone\s+number\s+not\s+used|rate\s*limit", re.IGNORECASE)
_IGNORANT_CHECKED = re.compile(r"(\d+)\s+websites?\s+checked", re.IGNORECASE)
IGNORANT_SITE_NAMES = {"amazon.com": "Amazon", "instagram.com": "Instagram", "snapchat.com": "Snapchat"}


def split_phone_for_ignorant(phone):
    """
    Normaliza el telefono (agrega '+' si falta) y lo separa con phonenumbers en
    (codigo_pais, numero_nacional) como digitos sin '+', que es lo que espera ignorant.
    Devuelve (numero_normalizado, cc, nacional) o None si no es valido.
    """
    raw = (phone or "").strip()
    number = normalize_phone_arg(raw)
    if number is None:
        print(f"[!] Numero no valido: '{_clean_text(raw, 60)}'.")
        print("[i] Usa el codigo de pais y solo digitos, por ejemplo: +12025550123 o 12025550123")
        return None
    phonenumbers = ensure_python_package("phonenumbers")
    if phonenumbers is None:
        return None
    try:
        parsed = phonenumbers.parse(number, None)
    except phonenumbers.NumberParseException as e:
        print(f"[!] Numero no valido: '{_clean_text(raw, 60)}' ({e}).")
        return None
    cc = str(parsed.country_code or "")
    national = str(parsed.national_number or "")
    if not cc.isdigit() or not national.isdigit():
        print(f"[!] No se pudo separar el codigo de pais de '{_clean_text(raw, 60)}'.")
        return None
    if not phonenumbers.is_valid_number(parsed):
        print("[i] Aviso: phonenumbers no considera valido este numero; se revisa de todos modos.")
    _note_added_plus(raw, number)
    return number, cc, national


def parse_ignorant_output(text):
    """
    Analiza la salida de ignorant 1.2 (--no-color --no-clear).
    Devuelve {"sites": [{"domain", "status"}...], "checked": int|None} con status
    "found" ([+]), "not_used" ([-]) o "rate_limit" ([x]). Ignora leyenda y creditos.
    """
    text = strip_ansi(text or "").replace("\r\n", "\n").replace("\r", "\n")
    sites = []
    checked = None
    seen = set()
    for raw in text.split("\n"):
        line = raw.strip()
        m_checked = _IGNORANT_CHECKED.search(line)
        if m_checked and checked is None:
            checked = int(m_checked.group(1))
            continue
        m = _IGNORANT_RESULT.match(line)
        if not m:
            continue
        mark, domain = m.group(1), m.group(2).strip().rstrip(",;")
        if _IGNORANT_LEGEND.search(line) or domain.lower() in seen:
            continue
        seen.add(domain.lower())
        status = "found" if mark == "+" else ("not_used" if mark == "-" else "rate_limit")
        sites.append({"domain": domain, "status": status})
    return {"sites": sites, "checked": checked}


IGNORANT_STATUS_ES = {"found": "Encontrado [+]", "not_used": "No usado [-]", "rate_limit": "Limite o error [x]"}


def write_ignorant_pdf(path, number, cc, national, results, generated_at=None):
    """PDF 1.4 (sin dependencias) con los resultados de ignorant."""
    path = Path(path)
    sites = list(results.get("sites") or [])
    found = [s for s in sites if s["status"] == "found"]
    not_used = [s for s in sites if s["status"] == "not_used"]
    limited = [s for s in sites if s["status"] == "rate_limit"]
    checked = results.get("checked")
    if not isinstance(checked, int) or checked < len(sites):
        checked = len(sites)
    generated_at = generated_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    green = (0.05, 0.45, 0.18)
    red = (0.70, 0.15, 0.10)
    gray = (0.40, 0.40, 0.40)

    doc = _PdfDoc()
    counts = [
        (f"Encontrado [+]: {len(found)}", green),
        (f"No usado [-]: {len(not_used)}", (0, 0, 0)),
        (f"Limite o error [x]: {len(limited)}", red if limited else (0, 0, 0)),
        (f"Total revisados: {checked}", (0, 0, 0)),
    ]
    y, header_next = _report_pdf_header(
        doc, f"CazadorRecon v{VERSION} - Reporte Ignorant", f"Telefono: {number}",
        [f"Fecha: {generated_at}", f"Codigo de pais: +{cc}    Numero nacional: {national}"], counts, None)
    lay = _ReportLayout(doc, header_next)
    y = lay.section(y, "Resultado por sitio", (0.10, 0.14, 0.20))
    order = {"found": 0, "rate_limit": 1, "not_used": 2}
    colors = {"found": green, "rate_limit": red, "not_used": (0, 0, 0)}
    if not sites:
        y = lay.paragraph(y, "No se pudieron leer resultados de ignorant.", size=10, color=(0, 0, 0))
    for s in sorted(sites, key=lambda s: order[s["status"]]):
        y = lay.ensure(y, 16)
        name = IGNORANT_SITE_NAMES.get(s["domain"].lower(), s["domain"])
        doc.text(lay.left, y, pdf_safe_text(name), 11, bold=True)
        x = lay.left + 110
        _pdf_link_text(doc, x, y, s["domain"], 10, domain_url(s["domain"]))
        status = IGNORANT_STATUS_ES[s["status"]]
        doc.text(lay.right - pdf_text_width(status, 10, True), y, status, 10, bold=True, color=colors[s["status"]])
        y -= 18
    y -= 8
    y = lay.section(y, "Notas", gray)
    for note in (
        "Instagram y Snapchat suelen limitar las consultas (limite de intentos) cuando se hacen sin proxies; "
        "[x] significa que el resultado es desconocido, no que el numero no tenga cuenta.",
        "ignorant revisa solo Amazon, Instagram y Snapchat, y puede dar falsos positivos o negativos si esos "
        "sitios cambian sus respuestas.",
        "Un resultado 'No usado' indica que el sitio no reconocio el numero en esa comprobacion.",
    ):
        y = lay.paragraph(y, "- " + note, size=9)
    _report_pdf_footer(doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(doc.build(title=f"CazadorRecon v{VERSION} - Reporte Ignorant - {number}"))
    return path


def ignorant_lookup(phone, open_pdf=True, want_pdf=None):
    """Ignorant: revisa si un telefono esta usado en Amazon, Instagram y Snapchat."""
    parts = split_phone_for_ignorant(phone)
    if parts is None:
        return False
    number, cc, national = parts
    binary = ensure_tool("ignorant")
    if not binary:
        return False
    out_dir = ensure_results_dir("ignorant")
    want = ask_want_pdf(want_pdf)
    print(f"\n[+] Ejecutando ignorant para: +{cc} {national}", flush=True)
    try:
        # Argumentos separados: codigo de pais y numero nacional, solo digitos (sin '+').
        result = subprocess.run([binary, "--no-color", "--no-clear", cc, national], check=False,
                                cwd=str(out_dir), capture_output=True, text=True, encoding="utf-8",
                                errors="replace", stdin=subprocess.DEVNULL, timeout=180)
    except subprocess.TimeoutExpired:
        print("[!] ignorant supero el tiempo maximo (180 s).")
        return False
    except OSError as e:
        print(f"[!] No se pudo ejecutar ignorant: {e}")
        return False
    output = (result.stdout or "") + (result.stderr or "")
    clean_output = strip_ansi(output).replace("\r", "\n")
    if clean_output.strip():
        print(clean_output, end="" if clean_output.endswith("\n") else "\n")
    if result.returncode != 0:
        return report_result("ignorant", result.returncode)
    digits = re.sub(r"\D", "", number)
    txt_path = out_dir / f"{sanitize_filename(digits, 'telefono')}_{timestamp()}.txt"
    txt_path.write_text(clean_output, encoding="utf-8")
    ok = report_result("ignorant", 0, txt_path)
    results = parse_ignorant_output(clean_output)
    if not want:
        pdf_skipped_note(txt_path)
        return ok
    try:
        pdf_path = pdf_output_path("ignorant", txt_path.stem)
        write_ignorant_pdf(pdf_path, number, cc, national, results)
    except Exception as e:
        print(f"[!] No se pudo generar el PDF de ignorant: {e}. El archivo .txt se conserva.")
        return ok
    n_found = sum(1 for s in results["sites"] if s["status"] == "found")
    print(f"[+] PDF guardado en: {pdf_path} ({n_found} sitio(s) encontrado(s))")
    _pdf_open_after(pdf_path, open_pdf)
    return ok


# ---------------------------------------------------------------------------
# Pivote correo -> usuario (candidatos + Gravatar publico, solo biblioteca estandar)
# ---------------------------------------------------------------------------

PIVOT_MAX_CANDIDATES = 8
GRAVATAR_TIMEOUT = 8
# Usuario aceptable como candidato: 3-30 caracteres, letras/numeros/punto/guion/guion bajo.
_PIVOT_CANDIDATE_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]{1,28}[A-Za-z0-9])$")

PIVOT_NETWORKS = (
    ("Instagram", "https://www.instagram.com/{u}/"),
    ("Facebook", "https://www.facebook.com/{u}"),
    ("TikTok", "https://www.tiktok.com/@{u}"),
    ("X (Twitter)", "https://x.com/{u}"),
    ("GitHub", "https://github.com/{u}"),
    ("Telegram", "https://t.me/{u}"),
)


def email_username_candidates(email, extra=None, limit=PIVOT_MAX_CANDIDATES):
    """
    Genera posibles usuarios a partir de la parte local del correo, ordenados del mas
    probable al menos probable, sin duplicados (sin distinguir mayusculas), de 3+ caracteres.
    extra: usuarios adicionales (p. ej. de Gravatar) que se agregan al final.
    """
    clean = normalize_email_arg(email)
    if clean is None:
        return []
    local = clean.split("@", 1)[0]
    base = local.split("+", 1)[0]
    out = []
    seen = set()

    def add(value):
        value = (value or "").strip().strip("._-")
        if not _PIVOT_CANDIDATE_RE.match(value):
            return
        key = value.lower()
        if key in seen:
            return
        seen.add(key)
        out.append(value)

    def variants(value):
        add(value)
        add(re.sub(r"[._-]+", "", value))
        add(re.sub(r"[._-]+", "_", value))
        add(re.sub(r"[._-]+", ".", value))

    variants(base)
    # Quitar digitos finales (p. ej. un ano) si lo que queda sigue siendo util.
    stripped = re.sub(r"[._-]?\d+$", "", base)
    if stripped and stripped != base:
        variants(stripped)
    for value in extra or []:
        add(str(value))
    return out[:limit]


def gravatar_hash(email):
    """SHA-256 del correo en minusculas y sin espacios (formato preferido por Gravatar)."""
    import hashlib

    normalized = (email or "").strip().lower().encode("utf-8")
    return hashlib.sha256(normalized).hexdigest()


def fetch_gravatar_profile(email, timeout=GRAVATAR_TIMEOUT):
    """
    Consulta el perfil publico JSON de Gravatar. Nunca lanza errores.
    Devuelve dict: status "found" | "not_found" | "error", "message", "profile" (dict o None), "url".
    """
    import json
    import urllib.error
    import urllib.request

    url = f"https://en.gravatar.com/{gravatar_hash(email)}.json"
    req = urllib.request.Request(url, headers={"User-Agent": HTTP_USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read(1024 * 1024)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {"status": "not_found", "message": "Sin perfil publico en Gravatar (404).", "profile": None, "url": url}
        return {"status": "error", "message": f"Gravatar respondio HTTP {e.code}.", "profile": None, "url": url}
    except (urllib.error.URLError, OSError, ValueError) as e:
        reason = getattr(e, "reason", e)
        return {"status": "error", "message": f"No se pudo consultar Gravatar: {_clean_text(str(reason), 120)}",
                "profile": None, "url": url}
    try:
        payload = json.loads(data.decode("utf-8", errors="replace"))
        entry = payload["entry"][0]
        if not isinstance(entry, dict):
            raise ValueError("entrada no valida")
    except (ValueError, KeyError, IndexError, TypeError):
        return {"status": "error", "message": "Respuesta de Gravatar no reconocida.", "profile": None, "url": url}

    def txt(value, max_len=300):
        return _clean_text(str(value), max_len) if value not in (None, "") else ""

    accounts = []
    for acc in entry.get("accounts") or []:
        if isinstance(acc, dict):
            accounts.append({
                "service": txt(acc.get("name") or acc.get("shortname") or acc.get("domain"), 60),
                "shortname": txt(acc.get("shortname"), 60),
                "username": txt(acc.get("username"), 80),
                "url": safe_http_url(acc.get("url")) or "",
            })
    photos = []
    for ph in entry.get("photos") or []:
        if isinstance(ph, dict) and safe_http_url(ph.get("value")):
            photos.append(ph["value"])
    profile = {
        "displayName": txt(entry.get("displayName"), 120),
        "preferredUsername": txt(entry.get("preferredUsername"), 80),
        "profileUrl": safe_http_url(entry.get("profileUrl")) or "",
        "aboutMe": txt(entry.get("aboutMe"), 300),
        "location": txt(entry.get("currentLocation"), 120),
        "thumbnailUrl": safe_http_url(entry.get("thumbnailUrl")) or "",
        "accounts": accounts,
        "photos": photos,
        "urls": [safe_http_url(u.get("value")) for u in (entry.get("urls") or [])
                 if isinstance(u, dict) and safe_http_url(u.get("value"))],
    }
    return {"status": "found", "message": "Perfil publico encontrado en Gravatar.", "profile": profile, "url": url}


def gravatar_candidate_usernames(profile):
    """Usuarios que aporta un perfil de Gravatar: preferredUsername y username de cuentas enlazadas."""
    if not profile:
        return []
    values = []
    pref = profile.get("preferredUsername") or ""
    # Gravatar genera nombres tipo 'g2-<hash>' cuando el usuario no eligio uno: no sirven como pista.
    if pref and not re.fullmatch(r"g\d+-[0-9a-f]{16,}", pref):
        values.append(pref)
    for acc in profile.get("accounts") or []:
        if acc.get("username"):
            values.append(acc["username"])
    return values


def pivot_social_links(username):
    """Enlaces directos de perfil publico para un usuario en las redes principales."""
    import urllib.parse

    quoted = urllib.parse.quote(username, safe="._-")
    return [(name, tpl.format(u=quoted)) for name, tpl in PIVOT_NETWORKS]


def write_pivot_pdf(path, email, candidates, gravatar, generated_at=None):
    """PDF 1.4 (sin dependencias) con el pivote correo -> usuario."""
    path = Path(path)
    generated_at = generated_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    green = (0.05, 0.45, 0.18)
    gray = (0.40, 0.40, 0.40)
    dark = (0.10, 0.14, 0.20)
    doc = _PdfDoc()
    status_label = {"found": "encontrado", "not_found": "sin perfil publico", "error": "error de consulta"}
    counts = [
        (f"Candidatos: {len(candidates)}", dark),
        (f"Gravatar: {status_label.get(gravatar.get('status'), gravatar.get('status'))}",
         green if gravatar.get("status") == "found" else gray),
    ]
    y, header_next = _report_pdf_header(
        doc, f"CazadorRecon v{VERSION} - Pivote Correo a Usuario", f"Email: {email}",
        [f"Fecha: {generated_at}"], counts, None)
    lay = _ReportLayout(doc, header_next)

    y = lay.section(y, f"Usuarios candidatos ({len(candidates)})", dark)
    if not candidates:
        y = lay.paragraph(y, "No se pudieron generar candidatos.", size=10)
    for idx, cand in enumerate(candidates, start=1):
        y = lay.ensure(y, 16)
        doc.text(lay.left, y, f"{idx}. {pdf_safe_text(cand)}", 11, bold=True)
        y -= 15
        for name, url in pivot_social_links(cand):
            y = lay.link_line(y, f"    {name}:", url, size=9, indent=12)
        y -= 6
    y -= 6

    y = lay.section(y, "Gravatar", dark)
    y = lay.paragraph(y, gravatar.get("message", ""), size=10, color=(0, 0, 0))
    profile = gravatar.get("profile")
    if profile:
        for label, key in (("Nombre", "displayName"), ("Usuario preferido", "preferredUsername"),
                           ("Ubicacion", "location"), ("Sobre mi", "aboutMe")):
            if profile.get(key):
                y = lay.paragraph(y, f"{label}: {profile[key]}", size=9, color=(0, 0, 0), indent=6)
        for label, key in (("Perfil", "profileUrl"), ("Miniatura", "thumbnailUrl")):
            if profile.get(key):
                y = lay.link_line(y, f"  {label}:", profile[key], size=9, indent=6)
        for ph in profile.get("photos") or []:
            y = lay.link_line(y, "  Foto:", ph, size=9, indent=6)
        for u in profile.get("urls") or []:
            y = lay.link_line(y, "  Enlace:", u, size=9, indent=6)
        accounts = profile.get("accounts") or []
        y = lay.paragraph(y, f"Cuentas enlazadas ({len(accounts)}):", size=9, color=(0, 0, 0), indent=6)
        for acc in accounts:
            text = acc.get("service") or "cuenta"
            if acc.get("username"):
                text += f" - usuario: {acc['username']}"
            if acc.get("url"):
                y = lay.link_line(y, f"    {text}:", acc["url"], size=9, indent=6)
            else:
                y = lay.paragraph(y, f"    {text}", size=9, indent=6)
    y -= 6
    y = lay.section(y, "Notas", gray)
    y = lay.paragraph(y, "Los candidatos son solo hipotesis derivadas del correo; comprueba cada perfil "
                         "antes de atribuirlo a una persona. Los enlaces abren perfiles publicos.")
    _report_pdf_footer(doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(doc.build(title=f"CazadorRecon v{VERSION} - Pivote - {email}"))
    return path


def _pivot_report_text(email, candidates, gravatar):
    lines = [
        f"Pivote Correo -> Usuario - CazadorRecon v{VERSION}",
        f"Fecha: {datetime.now().isoformat(timespec='seconds')}",
        f"Email: {email}",
        "",
        f"Usuarios candidatos ({len(candidates)}):",
    ]
    for idx, cand in enumerate(candidates, start=1):
        lines.append(f"  {idx}. {cand}")
        for name, url in pivot_social_links(cand):
            lines.append(f"       {name}: {url}")
    lines += ["", "Gravatar:", f"  {gravatar.get('message', '')}", f"  Consulta: {gravatar.get('url', '')}"]
    profile = gravatar.get("profile")
    if profile:
        for label, key in (("Nombre", "displayName"), ("Usuario preferido", "preferredUsername"),
                           ("Ubicacion", "location"), ("Sobre mi", "aboutMe"), ("Perfil", "profileUrl"),
                           ("Miniatura", "thumbnailUrl")):
            if profile.get(key):
                lines.append(f"  {label}: {profile[key]}")
        for ph in profile.get("photos") or []:
            lines.append(f"  Foto: {ph}")
        for u in profile.get("urls") or []:
            lines.append(f"  Enlace: {u}")
        for acc in profile.get("accounts") or []:
            lines.append(f"  Cuenta enlazada: {acc.get('service', '')} {acc.get('username', '')} {acc.get('url', '')}".rstrip())
    lines += ["", "Nota: los candidatos son hipotesis derivadas del correo; verificalos antes de atribuirlos."]
    return "\n".join(lines) + "\n"


def _pivot_offer_search(candidates):
    """Menu interactivo: ofrece buscar un candidato con Sherlock, Maigret o user-scanner. Enter = omitir."""
    if not candidates:
        return None
    print("\n[?] Buscar un candidato ahora?  1) Sherlock   2) Maigret   3) User Scanner (usuario)   [Enter = omitir]")
    try:
        choice = input("Opcion: ").strip()
        if choice not in ("1", "2", "3"):
            if choice:
                print("[i] Omitido.")
            return None
        print("Candidatos: " + ", ".join(f"{i}) {c}" for i, c in enumerate(candidates, start=1)))
        pick = input("Numero de candidato [Enter = 1]: ").strip() or "1"
    except EOFError:
        return None
    if not pick.isdigit() or not (1 <= int(pick) <= len(candidates)):
        print("[!] Numero de candidato no valido; se omite la busqueda.")
        return None
    cand = candidates[int(pick) - 1]
    if choice == "1":
        return username_search("sherlock", cand)
    if choice == "2":
        return username_search("maigret", cand)
    return user_scanner_lookup(cand, mode="username")


def email_pivot(email, open_pdf=True, interactive=False, gravatar_fetcher=None, want_pdf=None):
    """
    Pivote correo -> usuario: candidatos desde la parte local, perfil publico de Gravatar,
    enlaces directos a redes principales; guarda .txt en results/pivot/ y .pdf en cazador-resultados/.
    interactive=True ofrece encadenar con Sherlock/Maigret/user-scanner (solo menu).
    """
    clean = normalize_email_arg(email)
    if clean is None:
        print(f"[!] Correo no valido: '{_clean_text((email or '').strip(), 60)}'. Ejemplo: user@example.com")
        return False
    want = ask_want_pdf(want_pdf)
    print(f"\n[+] Pivote correo -> usuario para: {clean}", flush=True)
    base_candidates = email_username_candidates(clean)
    print("[*] Consultando perfil publico de Gravatar...", flush=True)
    gravatar = (gravatar_fetcher or fetch_gravatar_profile)(clean)
    extra = gravatar_candidate_usernames(gravatar.get("profile"))
    candidates = email_username_candidates(clean, extra=extra) if extra else base_candidates

    print(f"\n[+] Usuarios candidatos ({len(candidates)}):")
    for idx, cand in enumerate(candidates, start=1):
        origin = "  (desde Gravatar)" if cand not in base_candidates else ""
        print(f"    {idx}. {cand}{origin}")
    if candidates:
        print(f"\n[+] Enlaces directos para el candidato principal '{candidates[0]}':")
        for name, url in pivot_social_links(candidates[0]):
            print(f"    {name:<12} {url}")
        if len(candidates) > 1:
            print("[i] Los enlaces de los demas candidatos estan en el reporte .txt y .pdf.")

    print(f"\n[+] Gravatar: {gravatar.get('message', '')}")
    profile = gravatar.get("profile")
    if profile:
        for label, key in (("Nombre", "displayName"), ("Usuario preferido", "preferredUsername"),
                           ("Ubicacion", "location"), ("Sobre mi", "aboutMe"), ("Perfil", "profileUrl"),
                           ("Miniatura", "thumbnailUrl")):
            if profile.get(key):
                print(f"    {label}: {profile[key]}")
        for acc in profile.get("accounts") or []:
            print(f"    Cuenta enlazada: {acc.get('service', '')} {acc.get('username', '')} {acc.get('url', '')}".rstrip())

    txt_path = save_text("pivot", f"{sanitize_filename(clean, 'email')}_{timestamp()}.txt",
                         _pivot_report_text(clean, candidates, gravatar))
    print(f"\n[+] Resultado guardado en: {txt_path}")
    if not want:
        if len(candidates) > 1:
            for cand in candidates[1:]:
                print(f"\n[+] Enlaces directos para '{cand}':")
                for name, url in pivot_social_links(cand):
                    print(f"    {name:<12} {url}")
        pdf_skipped_note(txt_path)
    else:
      try:
        pdf_path = pdf_output_path("pivot", txt_path.stem)
        write_pivot_pdf(pdf_path, clean, candidates, gravatar)
        print(f"[+] PDF guardado en: {pdf_path}")
        _pdf_open_after(pdf_path, open_pdf)
      except Exception as e:
        print(f"[!] No se pudo generar el PDF del pivote: {e}. El archivo .txt se conserva.")

    if interactive:
        _pivot_offer_search(candidates)
    return True

# ---------------------------------------------------------------------------
# Imagen de perfil + busqueda inversa (opcion 13)
# Solo biblioteca estandar: urllib, hashlib, json, ipaddress, socket, struct.
# ---------------------------------------------------------------------------

IMAGE_MAX_BYTES = 10 * 1024 * 1024          # limite de descarga / archivo local (10 MB)
SERPAPI_UPLOAD_MAX_BYTES = 500 * 1024        # limite de la Image API de SerpApi (500 KB)
SERPAPI_TIMEOUT = 20
SERPAPI_MAX_MATCHES = 25
IMAGE_SOURCE_TYPES = ("auto", "telegram", "gravatar", "github", "url", "file")
IMAGE_FORMAT_EXT = {"JPEG": "jpg", "PNG": "png", "GIF": "gif", "WebP": "webp"}
IMAGE_FORMAT_MIME = {"JPEG": "image/jpeg", "PNG": "image/png", "GIF": "image/gif", "WebP": "image/webp"}
# SerpApi Image API acepta JPG/JPEG, PNG y WebP (no GIF), segun https://serpapi.com/image-api
SERPAPI_UPLOAD_FORMATS = {"JPEG", "PNG", "WebP"}

GITHUB_USERNAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$")

REVERSE_UPLOAD_LINKS = (
    ("Google Lens", "https://lens.google.com/"),
    ("Yandex Images", "https://yandex.com/images/"),
    ("Bing Visual Search", "https://www.bing.com/visualsearch"),
    ("TinEye", "https://tineye.com/"),
)

REVERSE_IMAGE_NOTES = (
    "Ninguna herramienta gratuita garantiza un porcentaje fijo de acierto: depende de la calidad de la "
    "foto y de si esta indexada publicamente.",
    "Google Lens evita identificar por rostro a personas particulares; Yandex suele ser el mas fuerte "
    "para rostros y escenas; TinEye encuentra copias exactas y la aparicion mas antigua.",
    "PimEyes y FaceCheck.ID son buscadores de rostros de pago y solo web.",
    "WhatsApp, Instagram, Facebook y TikTok no exponen fotos de perfil sin sesion en muchos casos: "
    "guarda la foto manualmente y usa la opcion de archivo local.",
)

_IMAGE_PREFIXES = {
    "github": "github", "gh": "github",
    "tg": "telegram", "telegram": "telegram",
    "gravatar": "gravatar", "email": "gravatar", "correo": "gravatar",
    "file": "file", "archivo": "file",
    "url": "url",
}


class ImageReconError(Exception):
    """Error controlado del modulo de imagenes (mensaje apto para mostrar)."""


def sniff_image_format(data):
    """Devuelve 'JPEG', 'PNG', 'GIF', 'WebP' segun los bytes magicos, o None."""
    data = bytes(data or b"")
    if data.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "GIF"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WebP"
    return None


def image_dimensions(data, fmt=None):
    """Dimensiones (ancho, alto) leidas de la cabecera, o None si no se pueden leer."""
    import struct

    data = bytes(data or b"")
    fmt = fmt or sniff_image_format(data)
    try:
        if fmt == "PNG" and len(data) >= 24:
            return struct.unpack(">II", data[16:24])
        if fmt == "GIF" and len(data) >= 10:
            return struct.unpack("<HH", data[6:10])
        if fmt == "WebP" and len(data) >= 30:
            chunk = data[12:16]
            if chunk == b"VP8X":
                w = int.from_bytes(data[24:27], "little") + 1
                h = int.from_bytes(data[27:30], "little") + 1
                return (w, h)
            if chunk == b"VP8L" and data[20] == 0x2F:
                bits = int.from_bytes(data[21:25], "little")
                return ((bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1)
            if chunk == b"VP8 " and data[23:26] == b"\x9d\x01\x2a":
                w, h = struct.unpack("<HH", data[26:30])
                return (w & 0x3FFF, h & 0x3FFF)
            return None
        if fmt == "JPEG":
            i = 2
            n = len(data)
            while i + 9 < n:
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7 or marker == 0xFF:
                    i += 2 if marker != 0xFF else 1
                    continue
                seg_len = struct.unpack(">H", data[i + 2:i + 4])[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return (w, h)
                if marker == 0xDA:
                    return None
                i += 2 + seg_len
    except (struct.error, IndexError, ValueError):
        return None
    return None


def _ip_is_public(ip_text):
    import ipaddress

    try:
        ip = ipaddress.ip_address(str(ip_text).split("%", 1)[0])
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    if getattr(ip, "sixtofour", None):
        ip = ip.sixtofour
    # 198.18.0.0/15 (RFC 2544, pruebas de red) lo usan proxies/DNS "fake-ip" de salida
    # para representar hosts publicos; no es una red local, asi que no se bloquea.
    if ip.version == 4 and ip in ipaddress.ip_network("198.18.0.0/15"):
        return True
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
                or ip.is_reserved or ip.is_unspecified
                or (ip.version == 6 and ip.is_site_local))


def validate_public_image_url(url, resolve=True):
    """
    Valida una URL remota http(s) y aplica proteccion SSRF basica: rechaza file:// y otros
    esquemas, credenciales en la URL, 'localhost', IPs literales no publicas y (si resolve)
    nombres que resuelven a direcciones loopback/privadas/link-local/reservadas.
    Devuelve (url_limpia, None) o (None, motivo).
    """
    import ipaddress
    import socket
    import urllib.parse

    raw = str(url or "").strip()
    if not raw:
        return None, "URL vacia."
    if any(ord(c) < 32 or ord(c) == 127 for c in raw) or any(c.isspace() for c in raw):
        return None, "La URL contiene espacios o caracteres de control."
    try:
        parts = urllib.parse.urlsplit(raw)
    except ValueError:
        return None, "URL no valida."
    scheme = (parts.scheme or "").lower()
    if scheme not in ("http", "https"):
        return None, f"Esquema no permitido ('{scheme or 'ninguno'}'): solo http:// o https://."
    if parts.username is not None or parts.password is not None:
        return None, "No se aceptan credenciales (usuario:clave@) en la URL."
    try:
        host = parts.hostname
        port = parts.port
    except ValueError:
        return None, "Puerto no valido en la URL."
    if not host:
        return None, "La URL no tiene host."
    host = host.rstrip(".").lower()
    if host == "localhost" or host.endswith(".localhost") or host.endswith(".local"):
        return None, "Host local no permitido."
    literal = None
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not _ip_is_public(str(literal)):
            return None, "Direccion IP local, privada o reservada no permitida."
    elif resolve:
        try:
            infos = socket.getaddrinfo(host, port or (443 if scheme == "https" else 80),
                                       proto=socket.IPPROTO_TCP)
        except (socket.gaierror, OSError, UnicodeError):
            return None, f"No se pudo resolver el host '{host}'."
        addrs = {info[4][0] for info in infos}
        if not addrs:
            return None, f"No se pudo resolver el host '{host}'."
        for addr in addrs:
            if not _ip_is_public(addr):
                return None, "El host resuelve a una direccion local, privada o reservada; no permitido."
    return raw, None


def _image_redirect_handler():
    import urllib.request

    class _ValidatingRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            clean, reason = validate_public_image_url(newurl, resolve=True)
            if clean is None:
                raise ImageReconError(f"Redireccion bloqueada: {reason}")
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    return _ValidatingRedirect()


def fetch_image_bytes(url, timeout=20, max_bytes=IMAGE_MAX_BYTES, accept="image/*,*/*;q=0.5"):
    """
    Descarga una imagen remota con urllib (sin dependencias), validando URL, redirecciones,
    tamano y contenido. Devuelve (datos, formato, url_final). Lanza ImageReconError.
    """
    import urllib.error
    import urllib.request

    clean, reason = validate_public_image_url(url, resolve=True)
    if clean is None:
        raise ImageReconError(reason)
    req = urllib.request.Request(clean, headers={"User-Agent": HTTP_USER_AGENT, "Accept": accept})
    opener = urllib.request.build_opener(_image_redirect_handler())
    try:
        with opener.open(req, timeout=timeout) as resp:
            status = getattr(resp, "status", None) or resp.getcode()
            ctype = (resp.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            clen = resp.headers.get("Content-Length")
            final_url = resp.geturl() or clean
            if clen and clen.isdigit() and int(clen) > max_bytes:
                raise ImageReconError(f"La imagen supera el limite de {max_bytes // (1024 * 1024)} MB.")
            data = resp.read(max_bytes + 1)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise ImageReconError("No encontrada (HTTP 404).")
        raise ImageReconError(f"El servidor respondio HTTP {e.code}.")
    except urllib.error.URLError as e:
        reason_txt = getattr(e, "reason", e)
        raise ImageReconError(f"No se pudo descargar: {_clean_text(str(reason_txt), 120)}")
    except (OSError, ValueError) as e:
        raise ImageReconError(f"No se pudo descargar: {_clean_text(str(e) or e.__class__.__name__, 120)}")
    if status and int(status) >= 400:
        raise ImageReconError(f"El servidor respondio HTTP {status}.")
    if len(data) > max_bytes:
        raise ImageReconError(f"La imagen supera el limite de {max_bytes // (1024 * 1024)} MB.")
    fmt = sniff_image_format(data)
    if fmt is None:
        detail = f" (Content-Type: {ctype})" if ctype else ""
        raise ImageReconError(f"El contenido descargado no es una imagen JPEG, PNG, GIF o WebP{detail}.")
    if ctype and not ctype.startswith("image/") and ctype not in ("application/octet-stream", "binary/octet-stream"):
        raise ImageReconError(f"El servidor no devolvio una imagen (Content-Type: {ctype}).")
    return data, fmt, final_url


def display_url_without_query(url):
    """URL sin query ni fragmento (evita mostrar posibles tokens en etiquetas)."""
    import urllib.parse

    try:
        p = urllib.parse.urlsplit(str(url or ""))
    except ValueError:
        return ""
    return urllib.parse.urlunsplit((p.scheme, p.netloc.split("@")[-1], p.path, "", ""))


def normalize_github_username(value):
    raw = (value or "").strip()
    m = re.fullmatch(r"(?:https?://)?(?:www\.)?github\.com/([^/?#\s]+)/?(?:[?#]\S*)?", raw, re.IGNORECASE)
    if m:
        raw = m.group(1)
    if raw.startswith("@"):
        raw = raw[1:]
    if not GITHUB_USERNAME_RE.match(raw):
        return None
    return raw


def detect_image_source(source):
    """
    Deteccion automatica del tipo de fuente. Devuelve (tipo, valor, nota).
    tipo es uno de telegram/gravatar/github/url/file, o None si esta vacio.
    """
    raw = (source or "").strip()
    if not raw:
        return None, raw, ""
    try:
        if Path(raw).expanduser().is_file():
            return "file", raw, ""
    except (OSError, ValueError, RuntimeError):
        pass
    m = re.match(r"^([A-Za-z]+):(.+)$", raw)
    if m and m.group(1).lower() in _IMAGE_PREFIXES and not raw.lower().startswith(("http://", "https://")):
        kind = _IMAGE_PREFIXES[m.group(1).lower()]
        return kind, m.group(2).strip(), ""
    low = raw.lower()
    if "://" in low or low.startswith(("http:", "https:", "file:", "ftp:", "data:")):
        if re.match(r"^https?://(?:www\.)?(?:t\.me|telegram\.me|telegram\.dog)/", low):
            return "telegram", raw, ""
        m_gh = re.match(r"^https?://(?:www\.)?github\.com/([^/?#\s]+)/?(?:[?#].*)?$", low)
        if m_gh and normalize_github_username(m_gh.group(1)):
            return "github", raw, ""
        return "url", raw, ""
    if _TELEGRAM_URL_RE.fullmatch(raw) and low.startswith(("t.me", "telegram.me", "www.t.me")):
        return "telegram", raw, ""
    if "@" in raw[1:] or ("@" in raw and not raw.startswith("@")):
        return "gravatar", raw, ""
    if raw.startswith("@"):
        return "telegram", raw, ""
    if raw.startswith(("~", "/", "./", "../")) or re.match(r"^[A-Za-z]:[\\/]", raw):
        return "file", raw, ""
    return "telegram", raw, ("[i] Usuario sin prefijo: se asume Telegram. Usa --image-type github para GitHub, "
                             "o los prefijos github: / tg:.")


def _telegram_avatar(value):
    import urllib.error

    name = normalize_telegram_username(value)
    if name is None:
        raise ImageReconError(f"Usuario de Telegram no valido: '{_clean_text(value, 60)}' (4-32 letras, numeros o _).")
    page = f"https://t.me/{name}"
    try:
        status, body = _http_get(page)
    except urllib.error.HTTPError as e:
        raise ImageReconError(f"Telegram respondio HTTP {e.code} para @{name}.")
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ImageReconError(f"No se pudo conectar con t.me: {_clean_text(str(getattr(e, 'reason', e)), 120)}")
    info = parse_telegram_page(body, name)
    notes = []
    if not info.get("existe"):
        notes.append(f"Telegram no muestra un perfil publico claro para @{name}.")
    image = (info.get("og_image") or "").strip()
    if image.startswith("//"):
        image = "https:" + image
    if not image or info.get("imagen_generica"):
        raise ImageReconError(f"@{name} no tiene foto de perfil publica en t.me (solo el logo generico de Telegram).")
    if not safe_http_url(image):
        raise ImageReconError("La imagen og:image de Telegram no es una URL http(s) valida.")
    if not info.get("tiene_foto"):
        notes.append("La pagina no muestra la foto en el bloque principal; se usa og:image.")
    data, fmt, final = fetch_image_bytes(image)
    return {
        "label": f"Telegram @{name}", "name": f"telegram_{name}", "public_url": image,
        "data": data, "fmt": fmt, "notes": notes, "page": page,
    }


def _gravatar_avatar(value):
    import urllib.parse

    email = normalize_email_arg(value)
    if email is None:
        raise ImageReconError(f"Correo no valido: '{_clean_text(value, 60)}'. Ejemplo: user@example.com")
    digest = gravatar_hash(email)
    url = f"https://www.gravatar.com/avatar/{digest}?s=512&d=404"
    try:
        data, fmt, final = fetch_image_bytes(url)
    except ImageReconError as e:
        if "404" in str(e):
            raise ImageReconError("Sin avatar publico en Gravatar para ese correo (HTTP 404).")
        raise
    domain = email.split("@", 1)[1]
    return {
        "label": f"Gravatar ({digest[:12]}..., dominio {domain})", "name": f"gravatar_{digest[:12]}",
        "public_url": url, "data": data, "fmt": fmt, "notes": [],
    }


def _github_avatar(value):
    import json
    import urllib.error
    import urllib.request

    name = normalize_github_username(value)
    if name is None:
        raise ImageReconError(f"Usuario de GitHub no valido: '{_clean_text(value, 60)}'.")
    api = f"https://api.github.com/users/{name}"
    req = urllib.request.Request(api, headers={
        "User-Agent": HTTP_USER_AGENT, "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read(1024 * 1024).decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise ImageReconError(f"El usuario de GitHub '{name}' no existe (HTTP 404).")
        if e.code in (403, 429):
            raise ImageReconError(f"GitHub limito las consultas (HTTP {e.code}); intentalo mas tarde.")
        raise ImageReconError(f"GitHub respondio HTTP {e.code}.")
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ImageReconError(f"No se pudo consultar GitHub: {_clean_text(str(getattr(e, 'reason', e)), 120)}")
    avatar = payload.get("avatar_url") if isinstance(payload, dict) else None
    if not avatar or not safe_http_url(avatar):
        raise ImageReconError("GitHub no devolvio avatar_url.")
    login = payload.get("login") or name
    data, fmt, final = fetch_image_bytes(avatar)
    return {
        "label": f"GitHub @{login}", "name": f"github_{login}", "public_url": avatar,
        "data": data, "fmt": fmt, "notes": [], "page": f"https://github.com/{login}",
    }


def _direct_url_image(value):
    import hashlib

    raw = (value or "").strip()
    clean, reason = validate_public_image_url(raw, resolve=False)
    if clean is None:
        raise ImageReconError(reason)
    data, fmt, final = fetch_image_bytes(clean)
    digest = hashlib.sha256(clean.encode("utf-8")).hexdigest()
    notes = []
    public = clean
    if "gravatar.com/avatar/" not in clean and urllib_query(clean):
        notes.append("La URL tiene parametros (query); se conserva completa porque puede ser necesaria "
                     "para descargar la imagen, y se envia a los buscadores inversos.")
    return {
        "label": f"URL {display_url_without_query(clean)}", "name": f"url_{digest[:12]}",
        "public_url": public, "data": data, "fmt": fmt, "notes": notes,
    }


def urllib_query(url):
    import urllib.parse

    try:
        return bool(urllib.parse.urlsplit(url).query)
    except ValueError:
        return False


def _local_file_image(value):
    raw = (value or "").strip()
    try:
        path = Path(raw).expanduser()
    except (OSError, ValueError, RuntimeError):
        raise ImageReconError("Ruta de archivo no valida.")
    if not path.is_file():
        raise ImageReconError(f"El archivo no existe: '{_clean_text(raw, 120)}'.")
    size = path.stat().st_size
    if size > IMAGE_MAX_BYTES:
        raise ImageReconError(f"El archivo supera el limite de {IMAGE_MAX_BYTES // (1024 * 1024)} MB.")
    if size == 0:
        raise ImageReconError("El archivo esta vacio.")
    data = path.read_bytes()
    fmt = sniff_image_format(data)
    if fmt is None:
        raise ImageReconError("El archivo no es una imagen JPEG, PNG, GIF o WebP.")
    return {
        "label": f"Archivo local {path.name}", "name": f"file_{sanitize_filename(path.stem, 'imagen', 40)}",
        "public_url": "", "data": data, "fmt": fmt, "notes": [], "local_path": path.resolve(),
    }


def build_reverse_image_links(image_url=None):
    """
    Enlaces de busqueda inversa. Devuelve {"by_url": [(motor, url)], "upload": [(motor, url)]}.
    by_url solo se llena si hay una URL publica http(s) de la imagen.
    """
    import urllib.parse

    by_url = []
    public = safe_http_url(image_url) if image_url else None
    if public:
        q = urllib.parse.quote(public, safe="")
        by_url = [
            ("Google Lens", f"https://lens.google.com/uploadbyurl?url={q}"),
            ("Yandex Images", f"https://yandex.com/images/search?rpt=imageview&url={q}"),
            ("Bing Visual Search", f"https://www.bing.com/images/search?view=detailv2&iss=sbi&q=imgurl:{q}"),
            ("TinEye", f"https://tineye.com/search?url={q}"),
        ]
    return {"by_url": by_url, "upload": list(REVERSE_UPLOAD_LINKS)}


def _redact_secret(text, secret):
    """Quita un secreto (y sus variantes codificadas) de un texto."""
    import urllib.parse

    text = str(text)
    if secret:
        variants = {secret, urllib.parse.quote(secret, safe=""), urllib.parse.quote_plus(secret)}
        for v in sorted(variants, key=len, reverse=True):
            if v:
                text = text.replace(v, "[REDACTED]")
    return re.sub(r"(api_key=)[^&\s\"']+", r"\1[REDACTED]", text, flags=re.IGNORECASE)


def _serpapi_request(url, data=None, headers=None, timeout=SERPAPI_TIMEOUT):
    """Peticion a SerpApi. Devuelve (status, bytes). Los errores HTTP devuelven su cuerpo."""
    import urllib.error
    import urllib.request

    hdrs = {"User-Agent": HTTP_USER_AGENT, "Accept": "application/json"}
    hdrs.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=hdrs, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return (getattr(resp, "status", None) or resp.getcode()), resp.read(8 * 1024 * 1024)
    except urllib.error.HTTPError as e:
        try:
            body = e.read(1024 * 1024)
        except Exception:
            body = b""
        return e.code, body


def build_multipart_image(field, filename, content, content_type, extra_fields=None, boundary=None):
    """Cuerpo multipart/form-data con un archivo y campos extra. Devuelve (body, content_type_header)."""
    import secrets

    boundary = boundary or ("----CazadorRecon" + secrets.token_hex(16))
    parts = []
    for key, value in (extra_fields or {}).items():
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode("utf-8"))
    safe_name = sanitize_filename(filename, "image")
    parts.append((f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{safe_name}\"\r\n"
                  f"Content-Type: {content_type}\r\n\r\n").encode("utf-8") + content + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def parse_serpapi_lens(payload, limit=SERPAPI_MAX_MATCHES):
    """Extrae coincidencias exactas y visuales de la respuesta JSON de Google Lens (SerpApi)."""
    out = []
    if not isinstance(payload, dict):
        return out
    for kind, key in (("exacta", "exact_matches"), ("visual", "visual_matches")):
        for item in payload.get(key) or []:
            if not isinstance(item, dict):
                continue
            out.append({
                "kind": kind,
                "title": _clean_text(str(item.get("title") or ""), 200),
                "link": safe_http_url(item.get("link")) or "",
                "source": _clean_text(str(item.get("source") or ""), 80),
                "thumbnail": safe_http_url(item.get("thumbnail")) or "",
            })
            if len(out) >= limit:
                return out
    return out


def serpapi_lens_search(image_url=None, file_path=None, image_format=None, api_key=None, requester=None):
    """
    Busqueda automatica en Google Lens via SerpApi (opcional).
    Devuelve dict: status "skipped" | "ok" | "error", message, matches.
    La clave nunca se incluye en mensajes (se redacta).
    """
    import json
    import urllib.parse

    key = (api_key if api_key is not None else os.environ.get("SERPAPI_API_KEY", "")).strip()
    if not key:
        return {"status": "skipped", "message": "SERPAPI_API_KEY no definida: omitiendo busqueda automatica en Google Lens.",
                "matches": []}
    requester = requester or _serpapi_request

    def fail(msg):
        return {"status": "error", "message": _redact_secret(msg, key), "matches": []}

    def parse_json(body):
        try:
            return json.loads(body.decode("utf-8", errors="replace"))
        except (ValueError, AttributeError):
            return None

    def error_text(status, payload):
        if isinstance(payload, dict) and payload.get("error"):
            return f"SerpApi respondio HTTP {status}: {_clean_text(str(payload.get('error')), 200)}"
        return f"SerpApi respondio HTTP {status}."

    try:
        image_id = None
        if image_url:
            params = {"engine": "google_lens", "url": image_url, "api_key": key}
        else:
            path = Path(file_path)
            size = path.stat().st_size
            if size > SERPAPI_UPLOAD_MAX_BYTES:
                return {"status": "skipped", "matches": [],
                        "message": (f"El archivo local pesa {size / 1024:.1f} KB y supera el limite de 500 KB de la "
                                    "Image API de SerpApi; se omite la subida. Usa una copia mas pequena o sube la "
                                    "imagen manualmente con los enlaces de subida.")}
            fmt = image_format or sniff_image_format(path.read_bytes()[:16])
            if fmt not in SERPAPI_UPLOAD_FORMATS:
                return {"status": "skipped", "matches": [],
                        "message": f"SerpApi solo acepta subir JPG, PNG o WebP (formato detectado: {fmt or 'desconocido'})."}
            body, ctype = build_multipart_image("image", path.name, path.read_bytes(), IMAGE_FORMAT_MIME[fmt],
                                                extra_fields={"api_key": key})
            status, resp = requester("https://serpapi.com/image", data=body, headers={"Content-Type": ctype},
                                     timeout=SERPAPI_TIMEOUT)
            payload = parse_json(resp)
            if status != 200 or not isinstance(payload, dict) or payload.get("error") or not payload.get("image_id"):
                return fail("No se pudo subir la imagen a SerpApi. " + error_text(status, payload))
            image_id = str(payload["image_id"])
            params = {"engine": "google_lens", "image_id": image_id, "api_key": key}
        url = "https://serpapi.com/search.json?" + urllib.parse.urlencode(params)
        status, resp = requester(url, timeout=SERPAPI_TIMEOUT)
        payload = parse_json(resp)
        if status != 200 or not isinstance(payload, dict) or payload.get("error"):
            return fail(error_text(status, payload))
        matches = parse_serpapi_lens(payload)
        mode = "por URL" if image_url else "por imagen subida"
        return {"status": "ok", "matches": matches, "mode": mode,
                "message": f"Google Lens (SerpApi, {mode}): {len(matches)} coincidencias."}
    except Exception as e:  # red, tiempo de espera, etc.
        reason = getattr(e, "reason", e)
        return fail(f"No se pudo consultar SerpApi: {_clean_text(str(reason) or e.__class__.__name__, 160)}")


def _fmt_size(size):
    return f"{size} bytes ({size / 1024:.1f} KB)"


def _image_report_text(meta, links, serp):
    lines = [
        f"Imagen de Perfil + Busqueda Inversa - CazadorRecon v{VERSION}",
        f"Fecha: {meta['generated_at']}",
        "",
        "Imagen:",
        f"  Tipo de fuente: {meta['source_type']}",
        f"  Fuente: {meta['label']}",
    ]
    if meta.get("public_url"):
        lines.append(f"  URL publica de la imagen: {meta['public_url']}")
    lines += [
        f"  Archivo: {meta['path']}",
        f"  Tamano: {_fmt_size(meta['size'])}",
        f"  Formato: {meta['format']}",
    ]
    if meta.get("dimensions"):
        lines.append(f"  Dimensiones: {meta['dimensions'][0]} x {meta['dimensions'][1]} px")
    lines.append(f"  SHA-256: {meta['sha256']}")
    for note in meta.get("notes") or []:
        lines.append(f"  Nota: {note}")
    lines.append("")
    if links["by_url"]:
        lines.append("Busqueda inversa por URL:")
        for name, url in links["by_url"]:
            lines.append(f"  {name}: {url}")
        lines.append("")
    lines.append("Subida manual (archivos locales o si un motor rechaza la URL):")
    for name, url in links["upload"]:
        lines.append(f"  {name}: {url}")
    if not links["by_url"]:
        lines.append("  (Sin URL publica de la imagen: sube el archivo manualmente en esos sitios.)")
    lines += ["", "Google Lens automatico (SerpApi):", f"  {serp.get('message', '')}"]
    for i, m in enumerate(serp.get("matches") or [], start=1):
        head = f"  {i}. [{m['kind']}] {m['title'] or '(sin titulo)'}"
        if m.get("source"):
            head += f" - {m['source']}"
        lines.append(head)
        if m.get("link"):
            lines.append(f"       {m['link']}")
    lines += ["", "Notas:"]
    lines += [f"  - {n}" for n in REVERSE_IMAGE_NOTES]
    return "\n".join(lines) + "\n"


def write_image_pdf(path, meta, links, serp):
    """PDF 1.4 (sin dependencias) con los datos de la imagen y enlaces clicables de busqueda inversa."""
    path = Path(path)
    dark = (0.10, 0.14, 0.20)
    green = (0.05, 0.45, 0.18)
    gray = (0.40, 0.40, 0.40)
    doc = _PdfDoc()
    counts = [
        (f"Formato: {meta['format']}", dark),
        (f"Tamano: {meta['size'] / 1024:.1f} KB", dark),
        (f"URL publica: {'si' if meta.get('public_url') else 'no'}", green if meta.get("public_url") else gray),
    ]
    y, header_next = _report_pdf_header(
        doc, f"CazadorRecon v{VERSION} - Imagen y Busqueda Inversa", meta["label"],
        [f"Fecha: {meta['generated_at']}"], counts, None)
    lay = _ReportLayout(doc, header_next)

    y = lay.section(y, "Imagen", dark)
    y = lay.paragraph(y, f"Tipo de fuente: {meta['source_type']}", size=9, color=(0, 0, 0))
    y = lay.paragraph(y, f"Fuente: {meta['label']}", size=9, color=(0, 0, 0))
    if meta.get("public_url"):
        y = lay.link_line(y, "URL publica:", meta["public_url"], size=9)
    y = lay.paragraph(y, f"Archivo: {meta['path']}", size=9, color=(0, 0, 0))
    y = lay.paragraph(y, f"Tamano: {_fmt_size(meta['size'])}", size=9, color=(0, 0, 0))
    y = lay.paragraph(y, f"Formato: {meta['format']}", size=9, color=(0, 0, 0))
    if meta.get("dimensions"):
        y = lay.paragraph(y, f"Dimensiones: {meta['dimensions'][0]} x {meta['dimensions'][1]} px", size=9, color=(0, 0, 0))
    y = lay.paragraph(y, f"SHA-256: {meta['sha256']}", size=9, color=(0, 0, 0))
    for note in meta.get("notes") or []:
        y = lay.paragraph(y, f"Nota: {note}", size=9)
    y -= 6

    if links["by_url"]:
        y = lay.section(y, "Busqueda inversa por URL", dark)
        for name, url in links["by_url"]:
            y = lay.link_line(y, f"{name}:", url, size=9)
        y -= 6
    y = lay.section(y, "Subida manual", dark)
    if not links["by_url"]:
        y = lay.paragraph(y, "Archivo local sin URL publica: sube el archivo manualmente en estos sitios.", size=9)
    else:
        y = lay.paragraph(y, "Usa estos sitios si un motor rechaza la URL de la imagen.", size=9)
    for name, url in links["upload"]:
        y = lay.link_line(y, f"{name}:", url, size=9)
    y -= 6

    y = lay.section(y, "Google Lens automatico (SerpApi)", dark)
    y = lay.paragraph(y, serp.get("message", ""), size=9, color=(0, 0, 0))
    for i, m in enumerate(serp.get("matches") or [], start=1):
        head = f"{i}. [{m['kind']}] {m['title'] or '(sin titulo)'}"
        if m.get("source"):
            head += f" - {m['source']}"
        y = lay.paragraph(y, head, size=9, color=(0, 0, 0))
        if m.get("link"):
            y = lay.link_line(y, "   ", m["link"], size=8, indent=10)
    y -= 6

    y = lay.section(y, "Notas", gray)
    for n in REVERSE_IMAGE_NOTES:
        y = lay.paragraph(y, f"- {n}", size=8)
    _report_pdf_footer(doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(doc.build(title=f"CazadorRecon v{VERSION} - Imagen - {meta['label']}"))
    return path


_IMAGE_HANDLERS = {
    "telegram": _telegram_avatar,
    "gravatar": _gravatar_avatar,
    "github": _github_avatar,
    "url": _direct_url_image,
    "file": _local_file_image,
}


def _image_missing_label(source_type, raw):
    if source_type == "gravatar":
        email = normalize_email_arg(raw)
        if email:
            return f"Gravatar ({gravatar_hash(email)[:12]}..., dominio {email.split('@', 1)[1]})"
    if source_type == "url":
        return f"URL {display_url_without_query(raw)}"
    if source_type == "file":
        return f"Archivo local {Path(raw).name}"
    return f"{source_type.capitalize()} {_clean_text(raw, 60)}"


def _image_missing_report(source_type, raw, reason, open_pdf, want_pdf=None):
    """Cuando no hay imagen publica (404), guarda igualmente un reporte con los enlaces de subida manual."""
    label = _image_missing_label(source_type, raw)
    meta = {
        "source_type": source_type, "label": label, "public_url": "", "path": "(sin imagen)",
        "size": 0, "format": "-", "sha256": "-", "dimensions": None,
        "notes": [f"No se obtuvo imagen: {reason}"],
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    links = build_reverse_image_links(None)
    serp = {"status": "skipped", "matches": [],
            "message": "Sin imagen: no se realiza busqueda automatica en Google Lens."}
    print("[i] Enlaces de subida manual:")
    for name, url in links["upload"]:
        print(f"    {name:<20} {url}")
    stem = sanitize_filename(f"{source_type}_sin_imagen", "imagen", 60)
    try:
        txt_path = save_text("images", f"{stem}_{timestamp()}.txt", _image_report_text(meta, links, serp))
        print(f"[+] Reporte guardado en: {txt_path}")
        if ask_want_pdf(want_pdf):
            pdf_path = pdf_output_path("images", txt_path.stem)
            write_image_pdf(pdf_path, meta, links, serp)
            print(f"[+] PDF guardado en: {pdf_path}")
            _pdf_open_after(pdf_path, open_pdf)
        else:
            print(_image_report_text(meta, links, serp))
            pdf_skipped_note(txt_path)
    except Exception as e:
        print(f"[!] No se pudo guardar el reporte: {e}")


def image_recon(source, source_type="auto", open_pdf=True, serpapi_requester=None, want_pdf=None):
    """
    Descarga una foto de perfil publica (Telegram og:image, Gravatar, GitHub, URL directa) o usa un
    archivo local, la guarda en results/images/ y genera enlaces de busqueda inversa (Google Lens,
    Yandex, Bing, TinEye) en .txt (results/images/) y .pdf (cazador-resultados/). Con SERPAPI_API_KEY consulta Google Lens via SerpApi.
    Devuelve el dict de metadatos, o None si falla.
    """
    import hashlib

    source_type = (source_type or "auto").strip().lower()
    if source_type not in IMAGE_SOURCE_TYPES:
        print(f"[!] Tipo de fuente no valido: '{_clean_text(source_type, 30)}'. Usa: {', '.join(IMAGE_SOURCE_TYPES)}.")
        return None
    raw = (source or "").strip()
    if not raw:
        print("[!] No se indico ninguna fuente de imagen.")
        return None
    note = ""
    if source_type == "auto":
        detected, raw, note = detect_image_source(raw)
        if detected is None:
            print("[!] No se indico ninguna fuente de imagen.")
            return None
        source_type = detected
    elif source_type != "url":
        m = re.match(r"^([A-Za-z]+):(.+)$", raw)
        if m and _IMAGE_PREFIXES.get(m.group(1).lower()) == source_type and source_type != "file":
            raw = m.group(2).strip()
    if note:
        print(note)

    want = ask_want_pdf(want_pdf)
    print(f"\n[+] Imagen de perfil ({source_type})...", flush=True)
    try:
        got = _IMAGE_HANDLERS[source_type](raw)
    except ImageReconError as e:
        print(f"[!] {e}")
        if "404" in str(e):
            _image_missing_report(source_type, raw, str(e), open_pdf, want_pdf=want)
        return None
    except OSError as e:
        print(f"[!] Error de archivo o red: {_clean_text(str(e), 120)}")
        return None

    data, fmt = got["data"], got["fmt"]
    ts = timestamp()
    folder = ensure_results_dir("images")
    stem = sanitize_filename(got["name"], "imagen", 60)
    if source_type == "file":
        image_path = got["local_path"]
    else:
        image_path = folder / f"{stem}_{ts}.{IMAGE_FORMAT_EXT[fmt]}"
        image_path.write_bytes(data)

    meta = {
        "source_type": source_type,
        "label": got["label"],
        "public_url": got.get("public_url") or "",
        "path": str(image_path),
        "size": len(data),
        "format": fmt,
        "sha256": hashlib.sha256(data).hexdigest(),
        "dimensions": image_dimensions(data, fmt),
        "notes": list(got.get("notes") or []),
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    print(f"[+] Fuente: {meta['label']}")
    if meta["public_url"]:
        print(f"[+] URL publica de la imagen: {meta['public_url']}")
    print(f"[+] Imagen {'usada' if source_type == 'file' else 'guardada'}: {image_path}")
    dims = f", {meta['dimensions'][0]}x{meta['dimensions'][1]} px" if meta["dimensions"] else ""
    print(f"    {fmt}, {_fmt_size(meta['size'])}{dims}")
    print(f"    SHA-256: {meta['sha256']}")
    for n in meta["notes"]:
        print(f"[i] {n}")

    links = build_reverse_image_links(meta["public_url"])
    print("\n[+] Busqueda inversa:")
    for name, url in links["by_url"]:
        print(f"    {name:<20} {url}")
    print("    Subida manual:")
    for name, url in links["upload"]:
        print(f"    {name:<20} {url}")

    key_set = bool(os.environ.get("SERPAPI_API_KEY", "").strip())
    if key_set:
        print("\n[*] Consultando Google Lens via SerpApi...", flush=True)
    if meta["public_url"]:
        serp = serpapi_lens_search(image_url=meta["public_url"], requester=serpapi_requester)
    else:
        serp = serpapi_lens_search(file_path=image_path, image_format=fmt, requester=serpapi_requester)
    tag = {"ok": "[+]", "skipped": "[i]", "error": "[!]"}.get(serp["status"], "[i]")
    print(f"\n{tag} {serp['message']}")
    for i, mch in enumerate(serp.get("matches") or [], start=1):
        head = f"    {i}. [{mch['kind']}] {mch['title'] or '(sin titulo)'}"
        if mch.get("source"):
            head += f" - {mch['source']}"
        print(head)
        if mch.get("link"):
            print(f"         {mch['link']}")

    base = f"{stem}_{ts}"
    txt_path = save_text("images", f"{base}.txt", _image_report_text(meta, links, serp))
    print(f"\n[+] Reporte guardado en: {txt_path}")
    if not want:
        pdf_skipped_note(txt_path)
        meta["txt"] = str(txt_path)
        meta["links"] = links
        meta["serpapi"] = serp
        return meta
    try:
        pdf_path = pdf_output_path("images", txt_path.stem)
        write_image_pdf(pdf_path, meta, links, serp)
        print(f"[+] PDF guardado en: {pdf_path}")
        _pdf_open_after(pdf_path, open_pdf)
    except Exception as e:
        print(f"[!] No se pudo generar el PDF de la imagen: {e}. El archivo .txt se conserva.")
    meta["txt"] = str(txt_path)
    meta["links"] = links
    meta["serpapi"] = serp
    return meta


def image_recon_menu():
    """Opcion 13 del menu: pregunta el tipo de fuente y el valor."""
    print("\nTipo de fuente:  1) Telegram   2) Gravatar (email)   3) GitHub   4) URL directa   5) Archivo local")
    choice = input("Opcion [Enter = automatico]: ").strip()
    types = {"1": "telegram", "2": "gravatar", "3": "github", "4": "url", "5": "file", "": "auto"}
    if choice not in types:
        print("[!] Opcion no valida. Usa 1-5 o Enter.")
        return None
    prompts = {
        "telegram": "Usuario Telegram (@usuario, usuario o https://t.me/usuario): ",
        "gravatar": "Email: ",
        "github": "Usuario GitHub: ",
        "url": "URL directa de la imagen (http/https): ",
        "file": "Ruta del archivo de imagen local: ",
        "auto": "Fuente (usuario, @usuario, email, URL o ruta de archivo): ",
    }
    kind = types[choice]
    value = input(prompts[kind]).strip().strip('"').strip("'") if kind == "file" else input(prompts[kind])
    return image_recon(value, source_type=kind)

# ---------------------------------------------------------------------------
# Utilidades comunes: WHOIS, ExifTool, theHarvester e IP (solo biblioteca estandar)
# ---------------------------------------------------------------------------

RESULT_FOLDERS += ["whois", "exif", "harvester", "ip"]

# Paquetes del sistema: nombre -> {termux: pkg, apt: paquete Debian/Kali, brew: formula}
SYSTEM_TOOL_PACKAGES = {
    "whois": {"termux": "whois", "apt": "whois", "brew": "whois"},
    "exiftool": {"termux": "exiftool", "apt": "libimage-exiftool-perl", "brew": "exiftool"},
    "mat2": {"termux": "mat2", "apt": "mat2", "brew": "mat2"},
    "theharvester": {"termux": "theharvester", "apt": "theharvester", "brew": "theharvester"},
}
TOOLS["whois"] = "Termux: pkg install whois | Debian/Kali: sudo apt install whois"
TOOLS["exiftool"] = "Termux: pkg install exiftool | Debian/Kali: sudo apt install libimage-exiftool-perl"
TOOLS["mat2"] = "Termux: pkg install mat2 | Debian/Kali: sudo apt install mat2"
# theHarvester no esta en PyPI con versiones reales (solo un 0.0.1 vacio) y su rama main
# exige Python >= 3.14; la etiqueta 4.11.1 funciona con Python >= 3.12.
HARVESTER_GIT = "git+https://github.com/laramies/theHarvester.git@4.11.1"
TOOLS["theharvester"] = ("Kali: sudo apt install theharvester | otros: "
                         f"{Path(sys.executable).name} -m pip install '{HARVESTER_GIT}'")


def system_install_command(package_map):
    """Comando para instalar un paquete del sistema segun el gestor disponible, o None."""
    if is_termux() and shutil.which("pkg"):
        return ["pkg", "install", "-y", package_map["termux"]]
    if sys.platform == "darwin" and shutil.which("brew"):
        return ["brew", "install", package_map["brew"]]
    apt = shutil.which("apt-get")
    if apt:
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            return [apt, "install", "-y", package_map["apt"]]
        sudo = shutil.which("sudo")
        if sudo:
            return [sudo, "-n", apt, "install", "-y", package_map["apt"]]
        return None
    if shutil.which("pkg"):
        return ["pkg", "install", "-y", package_map["termux"]]
    if shutil.which("brew"):
        return ["brew", "install", package_map["brew"]]
    return None


def find_any_tool(*names):
    """Primera ruta encontrada entre varios nombres de ejecutable (p. ej. theHarvester / theharvester)."""
    for name in names:
        found = find_tool(name)
        if found:
            return found
    return None


def ensure_system_tool(key, names=None, allow_pip_git=None):
    """
    Busca una herramienta del sistema (whois, exiftool, mat2, theharvester). Si falta y la
    instalacion automatica esta activada, intenta instalarla con pkg/apt/brew y, si se indica
    allow_pip_git, con pip desde git. Devuelve la ruta o None.
    """
    names = list(names or [key])
    found = find_any_tool(*names)
    if found:
        return found
    manual = TOOLS.get(key)
    label = names[0]
    if not AUTO_INSTALL or key in _INSTALL_FAILED:
        print(f"[!] '{label}' no esta instalado o no esta en el PATH.")
        print(f"[i] Instalalo con: {manual}")
        if not AUTO_INSTALL:
            print("[i] La instalacion automatica esta desactivada (--no-auto-install).")
        return None
    print(f"[*] Instalando dependencias para '{label}'...", flush=True)
    cmd = system_install_command(SYSTEM_TOOL_PACKAGES[key]) if key in SYSTEM_TOOL_PACKAGES else None
    if cmd is not None:
        _run_install(cmd)
        found = find_any_tool(*names)
        if found:
            print(f"[OK] '{label}' instalado correctamente.")
            return found
    if allow_pip_git:
        if shutil.which("git") is None:
            print("[!] Se necesita 'git' para instalar desde GitHub.")
        else:
            pip_install(allow_pip_git)
            found = find_any_tool(*names)
            if found:
                print(f"[OK] '{label}' instalado correctamente.")
                return found
    return _install_failed(key, manual)


# '?' y '=' se permiten porque aparecen en query strings de URL (se descartan al normalizar).
_DOMAIN_INPUT_BAD = re.compile(r"[\s;&|$`()<>\\\"'*\[\]{}!,@\\\\]")


def normalize_domain_arg(value):
    """
    Normaliza un dominio escrito por el usuario: quita esquema http(s), ruta, query,
    fragmento, puerto y punto final; convierte IDN a punycode y pasa a minusculas.
    Devuelve el dominio ASCII o None si no es valido (vacio, empieza por '-', espacios,
    caracteres de shell, credenciales, IPs, una sola etiqueta, etiquetas invalidas).
    """
    import ipaddress
    import urllib.parse

    raw = str(value or "").strip()
    if not raw or raw.startswith("-"):
        return None
    if _DOMAIN_INPUT_BAD.search(raw) or any(ord(c) < 32 or ord(c) == 127 for c in raw):
        return None
    if "://" in raw:
        try:
            parts = urllib.parse.urlsplit(raw)
            if parts.scheme.lower() not in ("http", "https") or parts.username is not None:
                return None
            host = parts.hostname or ""
            parts.port  # valida el puerto
        except ValueError:
            return None
    else:
        host = raw.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
        if ":" in host:
            host, port = host.rsplit(":", 1)
            if not port.isdigit():
                return None
    host = host.strip().rstrip(".")
    if not host or host.startswith("-") or host.startswith("."):
        return None
    try:
        ipaddress.ip_address(host)
        return None  # una IP no es un dominio
    except ValueError:
        pass
    try:
        ascii_host = host.encode("idna").decode("ascii").lower()
    except (UnicodeError, ValueError):
        return None
    if len(ascii_host) > 253 or not _DOMAIN_RE.match(ascii_host):
        return None
    return ascii_host


def resolve_host_ips(host, limit=16):
    """IPs (A/AAAA) de un host con socket.getaddrinfo. Devuelve lista ordenada (vacia si falla)."""
    import socket

    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, OSError, UnicodeError, ValueError):
        return []
    ips = []
    for info in infos:
        addr = str(info[4][0]).split("%", 1)[0]
        if addr not in ips:
            ips.append(addr)
    return sorted(ips)[:limit]


def reverse_dns(ip):
    """Nombre PTR de una IP con socket.gethostbyaddr, o None."""
    import socket

    try:
        name = socket.gethostbyaddr(ip)[0]
    except (socket.herror, socket.gaierror, OSError, UnicodeError):
        return None
    name = _clean_text(name, 253)
    return name or None


def _https_json(url, timeout=12, max_bytes=2 * 1024 * 1024, accept="application/json"):
    """
    GET HTTPS con urllib, solo redirecciones https, tiempo y tamano limitados.
    Devuelve (url_final, dict). Lanza excepciones de red/JSON al llamador.
    """
    import json
    import urllib.parse
    import urllib.request

    class _HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            target = urllib.parse.urljoin(req.full_url, newurl)
            if urllib.parse.urlsplit(target).scheme.lower() != "https":
                raise ValueError("redireccion no HTTPS bloqueada")
            return super().redirect_request(req, fp, code, msg, headers, target)

    if urllib.parse.urlsplit(url).scheme.lower() != "https":
        raise ValueError("solo se permiten URL https")
    req = urllib.request.Request(url, headers={"User-Agent": HTTP_USER_AGENT, "Accept": accept})
    opener = urllib.request.build_opener(_HttpsOnlyRedirect())
    with opener.open(req, timeout=timeout) as resp:
        data = resp.read(max_bytes + 1)
        final = resp.geturl() or url
    if len(data) > max_bytes:
        raise ValueError("respuesta demasiado grande")
    return final, json.loads(data.decode("utf-8", errors="replace"))


def _kv_lines(pairs):
    return [f"  {k}: {v}" for k, v in pairs if v not in (None, "", [])]


def _save_json(subfolder, filename, data):
    import json

    return save_text(subfolder, filename, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def _write_pdf_safely(pdf_path, writer, *args, label="reporte"):
    """Escribe un PDF; si falla, avisa y conserva los demas archivos. Devuelve la ruta o None."""
    try:
        writer(pdf_path, *args)
    except Exception as e:
        print(f"[!] No se pudo generar el PDF del {label}: {e}. Los demas archivos se conservan.")
        return None
    print(f"[+] PDF guardado en: {pdf_path}")
    return pdf_path


# ---------------------------------------------------------------------------
# WHOIS / Reconocimiento de Dominio (opcion 14, --whois)
# ---------------------------------------------------------------------------

WHOIS_TIMEOUT = 30
RDAP_TIMEOUT = 15
RDAP_MAX_BYTES = 2 * 1024 * 1024

_WHOIS_FIELDS = (
    ("Registrador", re.compile(r"^\s*(?:Registrar|Sponsoring Registrar|registrar)\s*:\s*(.+)$", re.I)),
    ("Creado", re.compile(r"^\s*(?:Creation Date|Created(?: On)?|Registered on|created)\s*:\s*(.+)$", re.I)),
    ("Expira", re.compile(r"^\s*(?:Registry Expiry Date|Expir\w* Date|Expiration Date|Expiry date|paid-till)\s*:\s*(.+)$", re.I)),
    ("Actualizado", re.compile(r"^\s*(?:Updated Date|Last Updated(?: On)?|changed)\s*:\s*(.+)$", re.I)),
    ("Organizacion", re.compile(r"^\s*(?:Registrant Organi[sz]ation|org)\s*:\s*(.+)$", re.I)),
    ("Pais", re.compile(r"^\s*(?:Registrant Country|country)\s*:\s*(.+)$", re.I)),
)
_WHOIS_NS = re.compile(r"^\s*(?:Name Server|nserver)\s*:\s*(\S+)", re.I)
_WHOIS_STATUS = re.compile(r"^\s*(?:Domain Status|status)\s*:\s*(\S+)", re.I)


def parse_whois_text(text):
    """Extrae campos basicos de una salida WHOIS (texto). Devuelve dict."""
    info = {"fields": [], "nameservers": [], "status": []}
    seen = set()
    for line in strip_ansi(text or "").splitlines():
        if line.lstrip().startswith(("%", "#")):
            continue
        for label, rx in _WHOIS_FIELDS:
            if label in seen:
                continue
            m = rx.match(line)
            if m:
                val = _clean_text(m.group(1), 200)
                if val:
                    info["fields"].append((label, val))
                    seen.add(label)
                break
        m = _WHOIS_NS.match(line)
        if m:
            ns = m.group(1).rstrip(".").lower()
            if ns and ns not in info["nameservers"]:
                info["nameservers"].append(ns)
        m = _WHOIS_STATUS.match(line)
        if m:
            st = m.group(1)
            if st not in info["status"]:
                info["status"].append(st)
    return info


def _vcard_value(entity, names=("fn", "org")):
    vcard = entity.get("vcardArray") if isinstance(entity, dict) else None
    if not (isinstance(vcard, list) and len(vcard) > 1 and isinstance(vcard[1], list)):
        return ""
    for want in names:
        for item in vcard[1]:
            if isinstance(item, list) and len(item) >= 4 and item[0] == want:
                val = item[3]
                if isinstance(val, list):
                    val = " ".join(str(v) for v in val if v)
                val = _clean_text(str(val), 200)
                if val:
                    return val
    return ""


def parse_rdap(data):
    """Extrae campos basicos de una respuesta RDAP de dominio. Devuelve dict."""
    info = {"fields": [], "nameservers": [], "status": []}
    if not isinstance(data, dict):
        return info
    name = data.get("ldhName") or data.get("unicodeName")
    if name:
        info["fields"].append(("Dominio", _clean_text(str(name), 253).lower()))
    for ent in data.get("entities") or []:
        if isinstance(ent, dict) and "registrar" in (ent.get("roles") or []):
            reg = _vcard_value(ent)
            if reg:
                info["fields"].append(("Registrador", reg))
            break
    labels = {"registration": "Creado", "expiration": "Expira", "last changed": "Actualizado",
              "last update of rdap database": "Base RDAP actualizada"}
    for ev in data.get("events") or []:
        if isinstance(ev, dict):
            label = labels.get(str(ev.get("eventAction", "")).lower())
            if label and ev.get("eventDate"):
                info["fields"].append((label, _clean_text(str(ev["eventDate"]), 60)))
    for ent in data.get("entities") or []:
        if isinstance(ent, dict) and "registrant" in (ent.get("roles") or []):
            org = _vcard_value(ent, ("org", "fn"))
            if org:
                info["fields"].append(("Organizacion", org))
            break
    for ns in data.get("nameservers") or []:
        if isinstance(ns, dict) and ns.get("ldhName"):
            n = str(ns["ldhName"]).rstrip(".").lower()
            if n not in info["nameservers"]:
                info["nameservers"].append(n)
    for st in data.get("status") or []:
        info["status"].append(_clean_text(str(st), 80))
    dnssec = data.get("secureDNS")
    if isinstance(dnssec, dict) and "delegationSigned" in dnssec:
        info["fields"].append(("DNSSEC", "firmado" if dnssec.get("delegationSigned") else "no firmado"))
    return info


def run_whois_binary(binary, domain, timeout=WHOIS_TIMEOUT):
    """Ejecuta 'whois <dominio>' sin shell. Devuelve (texto, error)."""
    try:
        p = subprocess.run([binary, domain],
                           check=False, capture_output=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return "", f"whois tardo mas de {timeout} s"
    except OSError as e:
        return "", f"no se pudo ejecutar whois: {e}"
    text = (p.stdout or b"").decode("utf-8", "replace") + (p.stderr or b"").decode("utf-8", "replace")
    text = strip_ansi(text)
    if not text.strip():
        return "", f"whois no devolvio datos (codigo {p.returncode})"
    return text, None


def rdap_lookup(domain, fetcher=None):
    """Consulta RDAP por HTTPS (rdap.org redirige al registro). Devuelve (datos, url_final, error)."""
    url = f"https://rdap.org/domain/{domain}"
    try:
        if fetcher is not None:
            final, data = fetcher(url)
        else:
            final, data = _https_json(url, timeout=RDAP_TIMEOUT, max_bytes=RDAP_MAX_BYTES,
                                      accept="application/rdap+json, application/json")
    except Exception as e:
        return None, url, _clean_text(str(e) or e.__class__.__name__, 160)
    if not isinstance(data, dict):
        return None, final, "respuesta RDAP no valida"
    return data, final, None


def _whois_report_text(rep):
    lines = [f"WHOIS / Reconocimiento de Dominio - CazadorRecon v{VERSION}",
             f"Fecha: {rep['generated_at']}", f"Dominio: {rep['domain']}", ""]
    lines.append("IPs resueltas (DNS):")
    lines += [f"  {ip}" for ip in rep["ips"]] or ["  (no resuelve)"]
    lines.append("")
    lines.append(f"Fuente: {rep['source']}")
    if rep["summary"]["fields"]:
        lines.append("Resumen:")
        lines += _kv_lines(rep["summary"]["fields"])
    if rep["summary"]["nameservers"]:
        lines.append("Servidores de nombres:")
        lines += [f"  {n}" for n in rep["summary"]["nameservers"]]
    if rep["summary"]["status"]:
        lines.append("Estado:")
        lines += [f"  {s}" for s in rep["summary"]["status"]]
    for note in rep["notes"]:
        lines.append(f"Nota: {note}")
    if rep.get("whois_text"):
        lines += ["", "Salida WHOIS completa:", rep["whois_text"].rstrip()]
    lines += ["", "Enlaces:", f"  Sitio: https://{rep['domain']}",
              f"  RDAP: https://rdap.org/domain/{rep['domain']}"]
    return "\n".join(lines) + "\n"


def write_whois_pdf(path, rep):
    """PDF 1.4 (sin dependencias) del reconocimiento WHOIS/RDAP de un dominio."""
    path = Path(path)
    dark = (0.10, 0.14, 0.20)
    green = (0.05, 0.45, 0.18)
    gray = (0.40, 0.40, 0.40)
    doc = _PdfDoc()
    s = rep["summary"]
    counts = [(f"IPs: {len(rep['ips'])}", dark), (f"Servidores NS: {len(s['nameservers'])}", dark),
              (f"Fuente: {rep['source_short']}", green)]
    y, header_next = _report_pdf_header(doc, f"CazadorRecon v{VERSION} - WHOIS de Dominio", rep["domain"],
                                        [f"Fecha: {rep['generated_at']}", f"Fuente: {rep['source']}"], counts, None)
    lay = _ReportLayout(doc, header_next)
    y = lay.section(y, "Dominio", dark)
    y = lay.link_line(y, "Sitio:", f"https://{rep['domain']}", size=9)
    y = lay.link_line(y, "RDAP:", f"https://rdap.org/domain/{rep['domain']}", size=9)
    y -= 6
    y = lay.section(y, "IPs resueltas (DNS)", dark)
    for ip in rep["ips"] or ["(no resuelve)"]:
        y = lay.paragraph(y, ip, size=9, color=(0, 0, 0))
    y -= 6
    if s["fields"] or s["nameservers"] or s["status"]:
        y = lay.section(y, "Resumen", dark)
        for k, v in s["fields"]:
            y = lay.paragraph(y, f"{k}: {v}", size=9, color=(0, 0, 0))
        if s["nameservers"]:
            y = lay.paragraph(y, "Servidores de nombres: " + ", ".join(s["nameservers"]), size=9, color=(0, 0, 0))
        if s["status"]:
            y = lay.paragraph(y, "Estado: " + ", ".join(s["status"]), size=9, color=(0, 0, 0))
        y -= 6
    if rep.get("whois_text"):
        y = lay.section(y, "Salida WHOIS completa", dark)
        for line in rep["whois_text"].splitlines():
            if line.strip():
                y = lay.paragraph(y, line.strip(), size=7, color=(0.15, 0.15, 0.15))
        y -= 6
    if rep["notes"]:
        y = lay.section(y, "Notas", gray)
        for n in rep["notes"]:
            y = lay.paragraph(y, f"- {n}", size=8)
    _report_pdf_footer(doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(doc.build(title=f"CazadorRecon v{VERSION} - WHOIS - {rep['domain']}"))
    return path


def whois_lookup(domain, open_pdf=True, rdap_fetcher=None, resolver=None, want_pdf=None):
    """
    WHOIS de un dominio con el binario 'whois' y respaldo RDAP por HTTPS (stdlib) si whois
    falta o falla (p. ej. puerto 43 bloqueado). Incluye resolucion DNS. Guarda .txt, .json
    (si se uso RDAP) y PDF en results/whois/. Devuelve el dict del reporte o None.
    """
    dom = normalize_domain_arg(domain)
    if not dom:
        print(f"[!] Dominio no valido: '{_clean_text(str(domain or ''), 80)}'. Ejemplo: example.com")
        return None
    want = ask_want_pdf(want_pdf)
    print(f"\n[+] WHOIS / Reconocimiento de dominio: {dom}", flush=True)
    notes = []
    ips = (resolver or resolve_host_ips)(dom)
    print("[+] IPs resueltas (DNS): " + (", ".join(ips) if ips else "(no resuelve)"))

    whois_text = ""
    rdap_data = None
    rdap_final = ""
    binary = ensure_system_tool("whois")
    source = ""
    if binary:
        print("[*] Consultando whois...", flush=True)
        whois_text, err = run_whois_binary(binary, dom)
        if err:
            notes.append(f"whois: {err}; se usa RDAP por HTTPS.")
            print(f"[!] whois: {err}. Se usa RDAP por HTTPS.")
            whois_text = ""
        else:
            source = "whois (puerto 43)"
    else:
        notes.append("El binario 'whois' no esta disponible; se usa RDAP por HTTPS.")
        print("[i] Se usa el respaldo RDAP por HTTPS (no necesita el binario whois ni el puerto 43).")

    summary = parse_whois_text(whois_text) if whois_text else {"fields": [], "nameservers": [], "status": []}
    if not whois_text:
        print("[*] Consultando RDAP...", flush=True)
        rdap_data, rdap_final, err = rdap_lookup(dom, rdap_fetcher)
        if err:
            notes.append(f"RDAP: {err}")
            print(f"[!] RDAP: {err}")
            rdap_data = None
        else:
            source = f"RDAP HTTPS ({rdap_final})"
            summary = parse_rdap(rdap_data)
    if not source:
        source = "sin datos WHOIS/RDAP"

    for k, v in summary["fields"]:
        print(f"    {k}: {v}")
    if summary["nameservers"]:
        print("    Servidores de nombres: " + ", ".join(summary["nameservers"]))
    if summary["status"]:
        print("    Estado: " + ", ".join(summary["status"]))

    rep = {
        "domain": dom, "ips": ips, "source": source,
        "source_short": "RDAP" if rdap_data is not None else ("whois" if whois_text else "ninguna"),
        "summary": summary, "notes": notes, "whois_text": whois_text,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    base = f"{sanitize_filename(dom, 'dominio')}_{timestamp()}"
    txt_path = save_text("whois", f"{base}.txt", _whois_report_text(rep))
    print(f"[+] Reporte guardado en: {txt_path}")
    if rdap_data is not None:
        json_path = _save_json("whois", f"{base}.json", rdap_data)
        print(f"[+] RDAP JSON guardado en: {json_path}")
    pdf_path = None
    if want:
        pdf_path = _write_pdf_safely(pdf_output_path("whois", txt_path.stem), write_whois_pdf, rep, label="WHOIS")
        if pdf_path:
            _pdf_open_after(pdf_path, open_pdf)
    else:
        if whois_text:
            print("\nSalida WHOIS completa:")
            print(whois_text.rstrip())
        pdf_skipped_note(txt_path)
    rep["txt"] = str(txt_path)
    rep["pdf"] = str(pdf_path) if pdf_path else None
    return rep if (whois_text or rdap_data is not None or ips) else None


# ---------------------------------------------------------------------------
# ExifTool - Metadatos de Archivos / Fotos (opcion 15, --exif, --clean)
# ---------------------------------------------------------------------------

EXIF_TIMEOUT = 60
MAT2_TIMEOUT = 120

# Campos sensibles para la privacidad: (etiqueta, claves exiftool en orden de preferencia)
EXIF_PRIVACY_FIELDS = (
    ("Camara (marca)", ("Make",)),
    ("Camara (modelo)", ("Model", "CameraModelName")),
    ("Lente", ("LensModel", "LensID")),
    ("Numero de serie", ("SerialNumber", "InternalSerialNumber", "LensSerialNumber")),
    ("Software", ("Software", "CreatorTool", "HistorySoftwareAgent")),
    ("Autor / creador", ("Artist", "Creator", "Author", "By-line", "XPAuthor")),
    ("Propietario", ("OwnerName", "CameraOwnerName", "Copyright")),
    ("Fecha de creacion", ("DateTimeOriginal", "CreateDate", "CreationDate", "MediaCreateDate")),
    ("Fecha de modificacion", ("ModifyDate", "FileModifyDate")),
    ("Titulo / descripcion", ("Title", "ImageDescription", "Description", "Caption-Abstract")),
    ("Comentario", ("Comment", "UserComment", "XPComment")),
    ("Dimensiones", ("ImageSize",)),
    ("Tipo MIME", ("MIMEType",)),
    ("Tipo de archivo", ("FileType",)),
    ("Tamano", ("FileSize",)),
)


def validate_local_file(path):
    """Valida una ruta local: debe existir y ser un archivo regular. Devuelve (Path, None) o (None, motivo)."""
    raw = str(path or "").strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        raw = raw[1:-1].strip()
    if not raw:
        return None, "No se indico ningun archivo."
    if any(ord(c) < 32 for c in raw):
        return None, "La ruta contiene caracteres de control."
    try:
        p = Path(raw).expanduser()
        if not p.exists():
            return None, f"El archivo no existe: {raw}"
        if p.is_dir():
            return None, f"La ruta es un directorio, no un archivo: {raw}"
        if not p.is_file():
            return None, f"La ruta no es un archivo regular: {raw}"
    except (OSError, ValueError, RuntimeError) as e:
        return None, f"Ruta no valida: {_clean_text(str(e), 120)}"
    return p, None


def parse_exif_json(text):
    """Lee la salida de 'exiftool -j'. Devuelve dict de metadatos o None."""
    import json

    text = (text or "").strip()
    start = text.find("[")
    if start < 0:
        return None
    try:
        data = json.loads(text[start:])
    except ValueError:
        return None
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return None


def parse_exif_text(text):
    """Lee la salida de texto de exiftool ('Etiqueta   : valor'). Devuelve dict."""
    meta = {}
    for line in (text or "").splitlines():
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip()
        if key and val.strip():
            meta[key] = val.strip()
    return meta or None


def _meta_get(meta, keys):
    lowered = {str(k).lower().replace(" ", ""): v for k, v in meta.items()}
    for k in keys:
        v = meta.get(k, lowered.get(k.lower()))
        if v not in (None, "", [], {}):
            if isinstance(v, (list, tuple)):
                v = ", ".join(str(x) for x in v)
            elif isinstance(v, dict):
                continue
            return _clean_text(str(v), 300)
    return None


def _coord_decimal(value, ref=None):
    """Convierte una coordenada GPS (numero o texto DMS) a grados decimales, o None."""
    import math

    if value is None or isinstance(value, bool):
        return None
    num = None
    if isinstance(value, (int, float)):
        num = float(value)
    else:
        s = str(value).strip()
        try:
            num = float(s)
        except ValueError:
            nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", s)]
            if not nums:
                return None
            num = nums[0] + (nums[1] / 60 if len(nums) > 1 else 0) + (nums[2] / 3600 if len(nums) > 2 else 0)
            hemi = re.search(r"[NSEW]\b", s.upper())
            if hemi and hemi.group(0) in "SW":
                num = -abs(num)
    if ref and str(ref).strip().upper()[:1] in ("S", "W"):
        num = -abs(num)
    if not math.isfinite(num):
        return None
    return num


def extract_gps(meta):
    """Devuelve (lat, lon, altitud_texto) si hay coordenadas GPS validas y finitas; si no, None."""
    lat = _coord_decimal(meta.get("GPSLatitude"), meta.get("GPSLatitudeRef"))
    lon = _coord_decimal(meta.get("GPSLongitude"), meta.get("GPSLongitudeRef"))
    if lat is None or lon is None:
        pos = meta.get("GPSPosition")
        if isinstance(pos, str) and "," in pos:
            a, b = pos.split(",", 1)
            lat, lon = _coord_decimal(a), _coord_decimal(b)
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    alt = meta.get("GPSAltitude")
    alt_txt = _clean_text(str(alt), 60) if alt not in (None, "") else None
    if alt_txt and str(meta.get("GPSAltitudeRef", "")).strip().lower().startswith(("1", "below")):
        alt_txt += " (bajo el nivel del mar)"
    return lat, lon, alt_txt


def osm_link(lat, lon):
    return f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lon:.6f}#map=16/{lat:.6f}/{lon:.6f}"


def exif_privacy_summary(meta):
    """Lista de (etiqueta, valor) con los campos sensibles presentes."""
    out = []
    for label, keys in EXIF_PRIVACY_FIELDS:
        v = _meta_get(meta, keys)
        if v:
            out.append((label, v))
    return out


def run_exiftool(binary, path):
    """Ejecuta exiftool -j (o texto) sobre el archivo, con '--' antes de la ruta. Devuelve (meta, error)."""
    target = str(Path(path).resolve())
    for args in (["-j", "-n", "--", target], ["-j", "--", target], ["--", target]):
        try:
            p = subprocess.run([binary, *args], check=False, capture_output=True, timeout=EXIF_TIMEOUT,
                               stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return None, f"exiftool tardo mas de {EXIF_TIMEOUT} s"
        except OSError as e:
            return None, f"no se pudo ejecutar exiftool: {e}"
        out = (p.stdout or b"").decode("utf-8", "replace")
        meta = parse_exif_json(out) if "-j" in args else parse_exif_text(out)
        if meta:
            return meta, None
    err = (p.stderr or b"").decode("utf-8", "replace").strip()
    return None, _clean_text(err, 200) or f"exiftool no devolvio metadatos (codigo {p.returncode})"


def mat2_cleaned_path(path):
    """Ruta que mat2 usa por defecto para la copia limpia: <nombre>.cleaned<ext>."""
    path = Path(path)
    return path.with_name(f"{path.stem}.cleaned{path.suffix}")


def clean_metadata_with_mat2(path):
    """
    Crea una copia sin metadatos con mat2 SIN tocar el original (nunca --inplace).
    Devuelve (ruta_limpia, None) o (None, motivo).
    """
    path = Path(path).resolve()
    binary = ensure_system_tool("mat2")
    if not binary:
        return None, "mat2 no esta disponible; el original no se modifico."
    expected = mat2_cleaned_path(path)
    if expected.exists():
        return None, f"Ya existe {expected}; no se sobrescribe. Muevelo o renombralo y vuelve a intentar."
    before = path.stat()
    folder = path.parent
    existing = set(folder.iterdir())
    try:
        p = subprocess.run([binary, "--", str(path)], check=False, capture_output=True,
                           timeout=MAT2_TIMEOUT, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return None, f"mat2 tardo mas de {MAT2_TIMEOUT} s"
    except OSError as e:
        return None, f"no se pudo ejecutar mat2: {e}"
    after = path.stat() if path.exists() else None
    if after is None or (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
        print("[!] Aviso: el archivo original cambio o desaparecio durante la limpieza.")
    cleaned = expected if expected.exists() else None
    if cleaned is None:
        new = [f for f in folder.iterdir() if f not in existing and ".cleaned" in f.name]
        cleaned = new[0] if new else None
    if cleaned is None:
        msg = ((p.stderr or b"") + (p.stdout or b"")).decode("utf-8", "replace").strip()
        return None, _clean_text(msg, 240) or f"mat2 no genero la copia limpia (codigo {p.returncode})"
    return cleaned, None


def _exif_report_text(rep):
    lines = [f"ExifTool - Metadatos de Archivos / Fotos - CazadorRecon v{VERSION}",
             f"Fecha: {rep['generated_at']}", f"Archivo: {rep['path']}", "",
             "Metadatos sensibles para la privacidad:"]
    lines += _kv_lines(rep["privacy"]) or ["  (no se encontraron campos sensibles conocidos)"]
    if rep["gps"]:
        lat, lon, alt = rep["gps"]
        lines.append(f"  GPS: {lat:.6f}, {lon:.6f}" + (f", altitud {alt}" if alt else ""))
        lines.append(f"  Mapa: {rep['map_url']}")
    else:
        lines.append("  GPS: sin coordenadas")
    if rep.get("cleaned"):
        lines += ["", f"Copia sin metadatos (mat2): {rep['cleaned']}", "El archivo original no se modifico."]
    lines += ["", f"Todos los metadatos ({len(rep['meta'])}):"]
    for k in sorted(rep["meta"], key=str):
        v = rep["meta"][k]
        if isinstance(v, (dict, list)):
            import json
            v = json.dumps(v, ensure_ascii=False)
        lines.append(f"  {k}: {_clean_text(str(v), 300)}")
    return "\n".join(lines) + "\n"


def write_exif_pdf(path, rep):
    """PDF 1.4 (sin dependencias) con los metadatos y el enlace al mapa si hay GPS."""
    path = Path(path)
    dark = (0.10, 0.14, 0.20)
    red = (0.70, 0.15, 0.10)
    green = (0.05, 0.45, 0.18)
    gray = (0.40, 0.40, 0.40)
    doc = _PdfDoc()
    counts = [(f"Metadatos: {len(rep['meta'])}", dark),
              (f"Campos sensibles: {len(rep['privacy'])}", red if rep["privacy"] else green),
              (f"GPS: {'si' if rep['gps'] else 'no'}", red if rep["gps"] else green)]
    y, header_next = _report_pdf_header(doc, f"CazadorRecon v{VERSION} - Metadatos (ExifTool)",
                                        Path(rep["path"]).name, [f"Fecha: {rep['generated_at']}"], counts, None)
    lay = _ReportLayout(doc, header_next)
    y = lay.section(y, "Archivo", dark)
    y = lay.paragraph(y, rep["path"], size=9, color=(0, 0, 0))
    y -= 6
    y = lay.section(y, "Metadatos sensibles para la privacidad", red)
    if not rep["privacy"]:
        y = lay.paragraph(y, "No se encontraron campos sensibles conocidos.", size=9)
    for k, v in rep["privacy"]:
        y = lay.paragraph(y, f"{k}: {v}", size=9, color=(0, 0, 0))
    if rep["gps"]:
        lat, lon, alt = rep["gps"]
        y = lay.paragraph(y, f"GPS: {lat:.6f}, {lon:.6f}" + (f", altitud {alt}" if alt else ""), size=9, color=red)
        y = lay.link_line(y, "Mapa:", rep["map_url"], size=9)
    else:
        y = lay.paragraph(y, "GPS: sin coordenadas", size=9)
    y -= 6
    if rep.get("cleaned"):
        y = lay.section(y, "Limpieza de metadatos (mat2)", green)
        y = lay.paragraph(y, f"Copia sin metadatos: {rep['cleaned']}", size=9, color=(0, 0, 0))
        y = lay.paragraph(y, "El archivo original no se modifico.", size=9)
        y -= 6
    y = lay.section(y, f"Todos los metadatos ({len(rep['meta'])})", dark)
    for k in sorted(rep["meta"], key=str):
        v = rep["meta"][k]
        if isinstance(v, (dict, list)):
            import json
            v = json.dumps(v, ensure_ascii=False)
        y = lay.paragraph(y, f"{k}: {_clean_text(str(v), 300)}", size=7, color=(0.15, 0.15, 0.15))
    y -= 6
    y = lay.section(y, "Notas", gray)
    y = lay.paragraph(y, "- Revisa los metadatos antes de compartir fotos: pueden revelar ubicacion, "
                         "dispositivo, autor y fechas.", size=8)
    y = lay.paragraph(y, "- Para crear una copia sin metadatos usa mat2 (opcion --clean); el original nunca se modifica.",
                      size=8)
    _report_pdf_footer(doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(doc.build(title=f"CazadorRecon v{VERSION} - Metadatos - {Path(rep['path']).name}"))
    return path


def exif_lookup(file_path, clean=False, interactive=False, open_pdf=True, want_pdf=None):
    """
    Lee metadatos de un archivo local con exiftool, resalta los campos sensibles (GPS, camara,
    autor, fechas...) y guarda .txt + PDF en results/exif/. Con clean (o si el usuario responde
    's' en modo interactivo) crea una copia limpia con mat2 sin tocar el original.
    """
    path, reason = validate_local_file(file_path)
    if path is None:
        print(f"[!] {reason}")
        return None
    binary = ensure_system_tool("exiftool")
    if not binary:
        return None
    want = ask_want_pdf(want_pdf)
    print(f"\n[+] ExifTool - metadatos de: {path}", flush=True)
    meta, err = run_exiftool(binary, path)
    if meta is None:
        print(f"[!] No se pudieron leer los metadatos: {err}")
        return None
    privacy = exif_privacy_summary(meta)
    gps = extract_gps(meta)
    print(f"[+] Metadatos leidos: {len(meta)}")
    print("[+] Metadatos sensibles para la privacidad:")
    for k, v in privacy:
        print(f"    {k}: {v}")
    if not privacy:
        print("    (no se encontraron campos sensibles conocidos)")
    map_url = None
    if gps:
        lat, lon, alt = gps
        map_url = osm_link(lat, lon)
        print(f"    GPS: {lat:.6f}, {lon:.6f}" + (f", altitud {alt}" if alt else ""))
        print(f"    Mapa: {map_url}")
    else:
        print("    GPS: sin coordenadas")

    do_clean = bool(clean)
    if interactive and not do_clean:
        try:
            ans = input("\nCrear una copia SIN metadatos con mat2? El original no se modifica [s/N]: ")
        except EOFError:
            ans = ""
        do_clean = ans.strip().lower() in ("s", "si", "y", "yes")
    cleaned = None
    if do_clean:
        cleaned, cerr = clean_metadata_with_mat2(path)
        if cleaned:
            print(f"[OK] Copia sin metadatos: {cleaned}")
            print(f"[i] El original se conserva intacto: {path}")
        else:
            print(f"[!] No se limpio el archivo: {cerr}")

    rep = {"path": str(path), "meta": meta, "privacy": privacy, "gps": gps, "map_url": map_url,
           "cleaned": str(cleaned) if cleaned else None,
           "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    base = f"{sanitize_filename(path.name, 'archivo')}_{timestamp()}"
    txt_path = save_text("exif", f"{base}.txt", _exif_report_text(rep))
    print(f"[+] Reporte guardado en: {txt_path}")
    pdf_path = None
    if want:
        pdf_path = _write_pdf_safely(pdf_output_path("exif", txt_path.stem), write_exif_pdf, rep, label="ExifTool")
        if pdf_path:
            _pdf_open_after(pdf_path, open_pdf)
    else:
        print(f"\nTodos los metadatos ({len(meta)}):")
        for k in sorted(meta, key=str):
            v = meta[k]
            if isinstance(v, (dict, list)):
                import json
                v = json.dumps(v, ensure_ascii=False)
            print(f"    {k}: {_clean_text(str(v), 300)}")
        pdf_skipped_note(txt_path)
    rep["txt"] = str(txt_path)
    rep["pdf"] = str(pdf_path) if pdf_path else None
    return rep


# ---------------------------------------------------------------------------
# theHarvester - OSINT de Dominio (opcion 16, --harvester)
# ---------------------------------------------------------------------------

HARVESTER_NAMES = ("theHarvester", "theharvester")
# Fuentes rapidas, gratuitas y sin clave de API compatibles con theHarvester 4.x.
HARVESTER_DEFAULT_SOURCES = "crtsh,certspotter,hackertarget,rapiddns,duckduckgo"
HARVESTER_TIMEOUT = 300
HARVESTER_PDF_MAX_HOSTS = 300
_HARVESTER_SOURCE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")


def normalize_harvester_sources(value):
    """Valida una lista de fuentes 'a,b,c'. Devuelve la lista normalizada o None."""
    raw = str(value or "").strip().lower()
    if not raw or raw.startswith("-"):
        return None
    parts = [p.strip() for p in raw.split(",")]
    out = []
    for p in parts:
        if not p or not _HARVESTER_SOURCE_RE.match(p):
            return None
        if p not in out:
            out.append(p)
    return ",".join(out) if out else None


def _hv_add(lst, value):
    value = _clean_text(str(value), 300)
    if value and value not in lst:
        lst.append(value)


def parse_harvester_json(data):
    """Extrae emails, hosts, IPs, ASNs y URLs del JSON de theHarvester (-f)."""
    res = {"emails": [], "hosts": [], "ips": [], "asns": [], "urls": []}
    if not isinstance(data, dict):
        return res
    mapping = {"emails": "emails", "hosts": "hosts", "ips": "ips", "asns": "asns", "urls": "urls",
               "interesting_urls": "urls", "vhosts": "hosts"}
    for key, dest in mapping.items():
        vals = data.get(key)
        if isinstance(vals, list):
            for v in vals:
                if isinstance(v, (str, int, float)):
                    _hv_add(res[dest], v)
    return res


_HV_SECTION = re.compile(r"^\[\*\]\s+(Emails found|Hosts found|IPs found|ASNS found|Interesting Urls found|URLs found)"
                         r"\s*:?\s*(\d+)?", re.I)
_HV_SECTION_MAP = {"emails found": "emails", "hosts found": "hosts", "ips found": "ips", "asns found": "asns",
                   "interesting urls found": "urls", "urls found": "urls"}


def parse_harvester_text(text):
    """Extrae resultados de la salida de texto de theHarvester por secciones."""
    res = {"emails": [], "hosts": [], "ips": [], "asns": [], "urls": []}
    current = None
    for line in strip_ansi(text or "").splitlines():
        s = line.strip()
        m = _HV_SECTION.match(s)
        if m:
            current = _HV_SECTION_MAP[m.group(1).lower()]
            continue
        if s.startswith("[") or s.startswith("*") and set(s) <= {"*"}:
            if s.startswith("["):
                current = None
            continue
        if not s or set(s) <= {"-"}:
            continue
        if current and " " not in s:
            _hv_add(res[current], s)
    return res


def merge_harvester_results(*results):
    out = {"emails": [], "hosts": [], "ips": [], "asns": [], "urls": []}
    for r in results:
        for k in out:
            for v in (r or {}).get(k, []):
                _hv_add(out[k], v)
    return out


def harvester_host_name(entry):
    """'sub.example.com:1.2.3.4' -> 'sub.example.com' (sin comodin '*.')."""
    host = str(entry or "").strip().split(":", 1)[0].strip().lower()
    return host[2:] if host.startswith("*.") else host


def harvester_host_ip(entry):
    parts = str(entry or "").strip().split(":", 1)
    return parts[1].strip() if len(parts) == 2 else ""


def run_harvester(binary, domain, sources, base, timeout=HARVESTER_TIMEOUT):
    """Ejecuta theHarvester sin shell. Devuelve (salida_texto, codigo, error)."""
    cmd = [binary, "-d", domain, "-b", sources, "-q", "-f", str(base)]
    try:
        p = subprocess.run(cmd, check=False, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
                           cwd=str(Path(base).parent))
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"")
        out = out.decode("utf-8", "replace") if isinstance(out, bytes) else str(out)
        return strip_ansi(out), None, f"theHarvester tardo mas de {timeout} s y se detuvo"
    except OSError as e:
        return "", None, f"no se pudo ejecutar theHarvester: {e}"
    out = (p.stdout or b"").decode("utf-8", "replace") + (p.stderr or b"").decode("utf-8", "replace")
    return strip_ansi(out), p.returncode, None


def _harvester_report_text(rep):
    r = rep["results"]
    lines = [f"theHarvester - OSINT de Dominio - CazadorRecon v{VERSION}", f"Fecha: {rep['generated_at']}",
             f"Dominio: {rep['domain']}", f"Fuentes: {rep['sources']}", ""]
    for key, label in (("emails", "Emails"), ("hosts", "Hosts / subdominios"), ("ips", "IPs"),
                       ("asns", "ASNs"), ("urls", "URLs")):
        lines.append(f"{label} ({len(r[key])}):")
        lines += [f"  {v}" for v in r[key]] or ["  (ninguno)"]
        lines.append("")
    for n in rep["notes"]:
        lines.append(f"Nota: {n}")
    lines += ["", "Salida de theHarvester:", rep["output"].rstrip()]
    return "\n".join(lines) + "\n"


def write_harvester_pdf(path, rep):
    """PDF 1.4 (sin dependencias) con conteos y hosts/URLs clicables."""
    path = Path(path)
    dark = (0.10, 0.14, 0.20)
    green = (0.05, 0.45, 0.18)
    gray = (0.40, 0.40, 0.40)
    r = rep["results"]
    doc = _PdfDoc()
    counts = [(f"Emails: {len(r['emails'])}", green), (f"Hosts: {len(r['hosts'])}", dark),
              (f"IPs: {len(r['ips'])}", dark), (f"ASNs: {len(r['asns'])}", dark), (f"URLs: {len(r['urls'])}", dark)]
    y, header_next = _report_pdf_header(doc, f"CazadorRecon v{VERSION} - theHarvester", rep["domain"],
                                        [f"Fecha: {rep['generated_at']}", f"Fuentes: {rep['sources']}"],
                                        counts, None)
    lay = _ReportLayout(doc, header_next)
    y = lay.section(y, "Dominio", dark)
    y = lay.link_line(y, "Sitio:", f"https://{rep['domain']}", size=9)
    y -= 6
    y = lay.section(y, f"Emails ({len(r['emails'])})", green)
    for e in r["emails"] or ["(ninguno)"]:
        y = lay.paragraph(y, e, size=9, color=(0, 0, 0))
    y -= 6
    y = lay.section(y, f"Hosts / subdominios ({len(r['hosts'])})", dark)
    if not r["hosts"]:
        y = lay.paragraph(y, "(ninguno)", size=9)
    items = []
    for h in r["hosts"][:HARVESTER_PDF_MAX_HOSTS]:
        name = harvester_host_name(h)
        ip = harvester_host_ip(h)
        items.append((f"{name} ({ip})" if ip else name, domain_url(name)))
    y = lay.columns(y, items, size=8)
    if len(r["hosts"]) > HARVESTER_PDF_MAX_HOSTS:
        y = lay.paragraph(y, f"... y {len(r['hosts']) - HARVESTER_PDF_MAX_HOSTS} mas (ver el archivo .txt / .json).",
                          size=8)
    y -= 6
    for key, label in (("ips", "IPs"), ("asns", "ASNs")):
        y = lay.section(y, f"{label} ({len(r[key])})", dark)
        if not r[key]:
            y = lay.paragraph(y, "(ninguno)", size=9)
        y = lay.columns(y, [(v, None) for v in r[key]], size=8)
        y -= 6
    y = lay.section(y, f"URLs ({len(r['urls'])})", dark)
    if not r["urls"]:
        y = lay.paragraph(y, "(ninguno)", size=9)
    for u in r["urls"][:HARVESTER_PDF_MAX_HOSTS]:
        y = lay.link_line(y, "", u, size=8)
    y -= 6
    if rep["notes"]:
        y = lay.section(y, "Notas", gray)
        for n in rep["notes"]:
            y = lay.paragraph(y, f"- {n}", size=8)
    _report_pdf_footer(doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(doc.build(title=f"CazadorRecon v{VERSION} - theHarvester - {rep['domain']}"))
    return path


def harvester_lookup(domain, sources=None, open_pdf=True, runner=None, want_pdf=None):
    """
    Ejecuta theHarvester sobre un dominio con fuentes publicas sin clave, guarda la salida
    (.txt, y .json/.xml si theHarvester los genera) y un PDF en results/harvester/.
    """
    import json

    dom = normalize_domain_arg(domain)
    if not dom:
        print(f"[!] Dominio no valido: '{_clean_text(str(domain or ''), 80)}'. Ejemplo: example.com")
        return None
    src = normalize_harvester_sources(sources if sources not in (None, "") else HARVESTER_DEFAULT_SOURCES)
    if not src:
        print(f"[!] Fuentes no validas: '{_clean_text(str(sources), 80)}'. Usa nombres separados por comas, "
              f"p. ej. {HARVESTER_DEFAULT_SOURCES}")
        return None
    binary = ensure_system_tool("theharvester", HARVESTER_NAMES, allow_pip_git=HARVESTER_GIT)
    if not binary:
        return None
    want = ask_want_pdf(want_pdf)
    print(f"\n[+] theHarvester - OSINT de dominio: {dom}", flush=True)
    print(f"[*] Fuentes: {src}", flush=True)
    folder = ensure_results_dir("harvester")
    # theHarvester recorta la extension en el ultimo punto (-f x.y -> x.json), asi que el nombre base no lleva puntos.
    base = folder / f"{sanitize_filename(dom, 'dominio').replace('.', '_')}_{timestamp()}"
    output, rc, err = (runner or run_harvester)(binary, dom, src, base)
    notes = []
    if err:
        notes.append(err)
        print(f"[!] {err}")
    elif rc not in (0, None):
        notes.append(f"theHarvester termino con codigo {rc}.")
        print(f"[!] theHarvester termino con codigo {rc}.")

    json_results = None
    json_path = Path(str(base) + ".json")
    if json_path.is_file():
        try:
            json_results = parse_harvester_json(json.loads(json_path.read_text(encoding="utf-8", errors="replace")))
        except (OSError, ValueError):
            notes.append("No se pudo leer el JSON generado por theHarvester.")
    results = merge_harvester_results(json_results, parse_harvester_text(output))
    for key, label in (("emails", "Emails"), ("hosts", "Hosts / subdominios"), ("ips", "IPs"),
                       ("asns", "ASNs"), ("urls", "URLs")):
        print(f"[+] {label}: {len(results[key])}")
        for v in results[key][:15]:
            print(f"    {v}")
        if len(results[key]) > 15:
            print(f"    ... y {len(results[key]) - 15} mas")

    rep = {"domain": dom, "sources": src, "results": results, "notes": notes, "output": output or "",
           "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    txt_path = Path(str(base) + ".txt")
    txt_path.write_text(_harvester_report_text(rep), encoding="utf-8")
    print(f"[+] Reporte guardado en: {txt_path}")
    for ext in (".json", ".xml"):
        p = Path(str(base) + ext)
        if p.is_file():
            print(f"[+] Archivo {ext} de theHarvester: {p}")
    pdf_path = None
    if want:
        pdf_path = _write_pdf_safely(pdf_output_path("harvester", base.name), write_harvester_pdf, rep, label="theHarvester")
        if pdf_path:
            _pdf_open_after(pdf_path, open_pdf)
    else:
        for key, label in (("emails", "Emails"), ("hosts", "Hosts / subdominios"), ("ips", "IPs"),
                           ("asns", "ASNs"), ("urls", "URLs")):
            if len(results[key]) > 15:
                print(f"\n[+] {label} (lista completa, {len(results[key])}):")
                for v in results[key]:
                    print(f"    {v}")
        pdf_skipped_note(txt_path)
    rep["txt"] = str(txt_path)
    rep["pdf"] = str(pdf_path) if pdf_path else None
    return rep if not err else None


# ---------------------------------------------------------------------------
# IP Geolocation / Recon (opcion 17, --ip)
# ---------------------------------------------------------------------------

IP_GEO_TIMEOUT = 10
IP_GEO_MAX_BYTES = 512 * 1024
IP_GEO_DISCLAIMER = ("La geolocalizacion por IP es APROXIMADA (nivel de pais/region/ciudad del proveedor, "
                     "NO una direccion exacta) y puede reflejar la ubicacion de una VPN, proxy o NAT del operador.")


def classify_ip(ip_text):
    """Devuelve (ip_normalizada, tipo) donde tipo es 'publica' o una descripcion local."""
    import ipaddress

    ip = ipaddress.ip_address(str(ip_text).split("%", 1)[0])
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped:
        ip = mapped
    checks = (("is_unspecified", "no especificada"), ("is_loopback", "loopback (local)"),
              ("is_link_local", "link-local"), ("is_multicast", "multicast"))
    for attr, label in checks:
        if getattr(ip, attr):
            return str(ip), label
    if ip.is_private:
        return str(ip), "privada"
    if ip.version == 6 and getattr(ip, "is_site_local", False):
        return str(ip), "site-local"
    if not _ip_is_public(str(ip)):
        return str(ip), "reservada"
    return str(ip), "publica"


def parse_ip_target(value, resolver=None):
    """
    Acepta una IPv4/IPv6 o un dominio. Devuelve (entrada, dominio_o_None, [ips], None)
    o (None, None, [], motivo).
    """
    import ipaddress

    raw = str(value or "").strip()
    if len(raw) >= 2 and raw[0] == "[" and "]" in raw:
        raw = raw[1:raw.index("]")]
    if not raw:
        return None, None, [], "No se indico ninguna IP ni dominio."
    if raw.startswith("-"):
        return None, None, [], "La entrada no puede empezar por '-'."
    try:
        ip = ipaddress.ip_address(raw.split("%", 1)[0])
        return str(ip), None, [str(ip)], None
    except ValueError:
        pass
    dom = normalize_domain_arg(raw)
    if not dom:
        return None, None, [], f"IP o dominio no valido: '{_clean_text(raw, 80)}'. Ejemplos: 8.8.8.8, example.com"
    ips = (resolver or resolve_host_ips)(dom)
    if not ips:
        return None, dom, [], f"No se pudo resolver el dominio {dom}."
    return dom, dom, ips, None


def _num_or_none(v):
    import math

    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def parse_ipwhois(data):
    """Normaliza la respuesta de https://ipwho.is/<ip>. Devuelve dict o None si fallo."""
    if not isinstance(data, dict) or data.get("success") is False:
        return None
    conn = data.get("connection") if isinstance(data.get("connection"), dict) else {}
    tz = data.get("timezone") if isinstance(data.get("timezone"), dict) else {}
    asn = conn.get("asn")
    return {
        "source": "ipwho.is",
        "country": _clean_text(str(data.get("country") or ""), 100),
        "country_code": _clean_text(str(data.get("country_code") or ""), 10),
        "region": _clean_text(str(data.get("region") or ""), 100),
        "city": _clean_text(str(data.get("city") or ""), 100),
        "postal": _clean_text(str(data.get("postal") or ""), 30),
        "timezone": _clean_text(str(tz.get("id") or ""), 60),
        "isp": _clean_text(str(conn.get("isp") or ""), 150),
        "org": _clean_text(str(conn.get("org") or ""), 150),
        "asn": f"AS{asn}" if asn not in (None, "") else "",
        "lat": _num_or_none(data.get("latitude")),
        "lon": _num_or_none(data.get("longitude")),
    }


def parse_ipinfo(data):
    """Normaliza la respuesta de https://ipinfo.io/<ip>/json. Devuelve dict o None si fallo."""
    if not isinstance(data, dict) or data.get("error") or not (data.get("country") or data.get("city") or data.get("org")):
        return None
    lat = lon = None
    loc = str(data.get("loc") or "")
    if "," in loc:
        a, b = loc.split(",", 1)
        lat, lon = _num_or_none(a), _num_or_none(b)
    org = _clean_text(str(data.get("org") or ""), 150)
    asn = ""
    m = re.match(r"^(AS\d+)\s*(.*)$", org)
    if m:
        asn, org = m.group(1), m.group(2)
    return {
        "source": "ipinfo.io",
        "country": _clean_text(str(data.get("country") or ""), 100),
        "country_code": _clean_text(str(data.get("country") or ""), 10),
        "region": _clean_text(str(data.get("region") or ""), 100),
        "city": _clean_text(str(data.get("city") or ""), 100),
        "postal": _clean_text(str(data.get("postal") or ""), 30),
        "timezone": _clean_text(str(data.get("timezone") or ""), 60),
        "isp": org,
        "org": org,
        "asn": asn,
        "lat": lat,
        "lon": lon,
    }


def geolocate_ip(ip, fetcher=None):
    """Consulta ipwho.is y, si falla, ipinfo.io (HTTPS, sin clave). Devuelve (geo, notas)."""
    import urllib.parse

    fetch = fetcher or (lambda url: _https_json(url, timeout=IP_GEO_TIMEOUT, max_bytes=IP_GEO_MAX_BYTES)[1])
    q = urllib.parse.quote(ip, safe=":.")
    notes = []
    for url, parser, name in ((f"https://ipwho.is/{q}", parse_ipwhois, "ipwho.is"),
                              (f"https://ipinfo.io/{q}/json", parse_ipinfo, "ipinfo.io")):
        try:
            geo = parser(fetch(url))
        except Exception as e:
            notes.append(f"{name}: {_clean_text(str(e) or e.__class__.__name__, 120)}")
            continue
        if geo:
            return geo, notes
        notes.append(f"{name}: sin datos utiles")
    return None, notes


def _valid_coords(lat, lon):
    return lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180


def _ip_entry_lines(e):
    lines = [f"IP: {e['ip']}  ({e['kind']})"]
    if e.get("reverse"):
        lines.append(f"  DNS inverso: {e['reverse']}")
    geo = e.get("geo")
    if e["kind"] != "publica":
        lines.append("  IP local/privada/reservada: no se consulta ningun servicio externo de geolocalizacion.")
    elif not geo:
        lines.append("  Geolocalizacion: no disponible.")
    else:
        lines.append(f"  Fuente: {geo['source']}")
        lines += _kv_lines([("Pais", geo["country"]), ("Region", geo["region"]), ("Ciudad", geo["city"]),
                            ("Codigo postal", geo["postal"]), ("Zona horaria", geo["timezone"]),
                            ("ISP", geo["isp"]), ("Organizacion", geo["org"]), ("ASN", geo["asn"])])
        if _valid_coords(geo["lat"], geo["lon"]):
            lines.append(f"  Coordenadas aproximadas: {geo['lat']:.4f}, {geo['lon']:.4f}")
            lines.append(f"  Mapa: {osm_link(geo['lat'], geo['lon'])}")
    for n in e.get("notes") or []:
        lines.append(f"  Nota: {n}")
    return lines


def _ip_report_text(rep):
    lines = [f"IP Geolocation / Recon - CazadorRecon v{VERSION}", f"Fecha: {rep['generated_at']}",
             f"Objetivo: {rep['target']}"]
    if rep.get("domain"):
        lines.append(f"Dominio resuelto: {rep['domain']} -> {', '.join(e['ip'] for e in rep['entries'])}")
    lines.append("")
    for e in rep["entries"]:
        lines += _ip_entry_lines(e)
        lines.append("")
    lines += ["Aviso:", f"  {IP_GEO_DISCLAIMER}"]
    return "\n".join(lines) + "\n"


def write_ip_pdf(path, rep):
    """PDF 1.4 (sin dependencias) de geolocalizacion de IP con enlace a OpenStreetMap."""
    path = Path(path)
    dark = (0.10, 0.14, 0.20)
    accent = (0.70, 0.35, 0.05)
    gray = (0.40, 0.40, 0.40)
    doc = _PdfDoc()
    public = sum(1 for e in rep["entries"] if e["kind"] == "publica")
    counts = [(f"IPs: {len(rep['entries'])}", dark), (f"Publicas: {public}", dark)]
    y, header_next = _report_pdf_header(doc, f"CazadorRecon v{VERSION} - IP Geolocation", rep["target"],
                                        [f"Fecha: {rep['generated_at']}"], counts, None)
    lay = _ReportLayout(doc, header_next)
    if rep.get("domain"):
        y = lay.section(y, "Dominio", dark)
        y = lay.link_line(y, "Sitio:", f"https://{rep['domain']}", size=9)
        y -= 6
    for e in rep["entries"]:
        y = lay.section(y, f"IP {e['ip']} ({e['kind']})", dark)
        for line in _ip_entry_lines(e)[1:]:
            s = line.strip()
            if s.startswith("Mapa: "):
                y = lay.link_line(y, "Mapa:", s[6:], size=9)
            else:
                y = lay.paragraph(y, s, size=9, color=(0, 0, 0))
        y -= 6
    y = lay.section(y, "Aviso", accent)
    y = lay.paragraph(y, IP_GEO_DISCLAIMER, size=9, color=accent)
    y = lay.paragraph(y, "Fuentes: ipwho.is (principal) e ipinfo.io (respaldo), sin clave de API.", size=8, color=gray)
    _report_pdf_footer(doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(doc.build(title=f"CazadorRecon v{VERSION} - IP - {rep['target']}"))
    return path


def ip_lookup(value, open_pdf=True, fetcher=None, resolver=None, rdns=None, want_pdf=None):
    """
    Geolocalizacion aproximada de una IP o dominio. Las IPs privadas/locales/reservadas se
    informan localmente sin enviarlas a servicios externos. Guarda .txt, .json y PDF en results/ip/.
    """
    target, dom, ips, reason = parse_ip_target(value, resolver)
    if target is None:
        print(f"[!] {reason}")
        return None
    want = ask_want_pdf(want_pdf)
    print(f"\n[+] IP Geolocation / Recon: {target}", flush=True)
    if dom:
        print(f"[+] {dom} resuelve a: {', '.join(ips)}")
    entries = []
    for ip in ips:
        norm, kind = classify_ip(ip)
        e = {"ip": norm, "kind": kind, "reverse": (rdns or reverse_dns)(norm), "geo": None, "notes": []}
        if kind == "publica":
            print(f"[*] Consultando geolocalizacion de {norm}...", flush=True)
            e["geo"], e["notes"] = geolocate_ip(norm, fetcher)
        entries.append(e)
        for line in _ip_entry_lines(e):
            print(line)
    print(f"\n[i] {IP_GEO_DISCLAIMER}")

    rep = {"target": target, "domain": dom, "entries": entries,
           "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    safe = sanitize_filename(target.replace(":", "_"), "ip")
    base = f"{safe}_{timestamp()}"
    txt_path = save_text("ip", f"{base}.txt", _ip_report_text(rep))
    print(f"[+] Reporte guardado en: {txt_path}")
    _save_json("ip", f"{base}.json", {k: v for k, v in rep.items()})
    print(f"[+] JSON guardado en: {txt_path.with_suffix('.json')}")
    pdf_path = None
    if want:
        pdf_path = _write_pdf_safely(pdf_output_path("ip", txt_path.stem), write_ip_pdf, rep, label="IP")
        if pdf_path:
            _pdf_open_after(pdf_path, open_pdf)
    else:
        pdf_skipped_note(txt_path)
    rep["txt"] = str(txt_path)
    rep["pdf"] = str(pdf_path) if pdf_path else None
    return rep


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser():
    parser = argparse.ArgumentParser(
        prog="cazadorrecon.py",
        description=f"CazadorRecon v{VERSION} - Kit OSINT para Termux y Linux. "
                    "Sin opciones abre el menu interactivo.",
    )
    parser.add_argument("--menu", action="store_true", help="abre el menu interactivo")
    parser.add_argument("--version", action="version", version=f"CazadorRecon v{VERSION}")
    parser.add_argument("--no-auto-install", action="store_true",
                        help="no instala automaticamente las herramientas o librerias faltantes")
    parser.add_argument("--phone", metavar="NUMERO",
                        help="muestra informacion de un telefono (ej. +12025550123 o 12025550123; el + se agrega solo)")
    parser.add_argument("--phoneinfoga", metavar="NUMERO",
                        help="escanea un telefono con PhoneInfoga (se instala solo si falta)")
    parser.add_argument("--telegram", metavar="USUARIO",
                        help="Telegram OSINT: consulta el perfil publico t.me/<usuario>")
    parser.add_argument("--whatsapp", metavar="NUMERO",
                        help="WhatsApp OSINT: datos del numero y enlaces wa.me para verificar manualmente")
    parser.add_argument("--user-scanner-email", metavar="EMAIL",
                        help="User Scanner: busca un correo en ~200 sitios (se instala solo si falta) y genera PDF")
    parser.add_argument("--user-scanner-user", metavar="USUARIO",
                        help="User Scanner: busca un usuario en ~2500 sitios (se instala solo si falta) y genera PDF")
    parser.add_argument("--ignorant", metavar="NUMERO",
                        help="Ignorant: revisa un telefono en Amazon, Instagram y Snapchat y genera PDF")
    parser.add_argument("--pivot", metavar="EMAIL",
                        help="Pivote correo -> usuario: candidatos, Gravatar publico y enlaces a redes (PDF)")
    parser.add_argument("--image", metavar="FUENTE",
                        help="imagen de perfil (Telegram, Gravatar, GitHub, URL o archivo local) y busqueda inversa (PDF)")
    parser.add_argument("--image-type", choices=list(IMAGE_SOURCE_TYPES), default="auto",
                        help="tipo de fuente para --image (por defecto: auto)")
    parser.add_argument("--whois", metavar="DOMINIO",
                        help="WHOIS / reconocimiento de dominio (whois o respaldo RDAP por HTTPS) con DNS y PDF")
    parser.add_argument("--exif", metavar="ARCHIVO",
                        help="ExifTool: lee los metadatos de un archivo o foto local y genera PDF")
    parser.add_argument("--clean", action="store_true",
                        help="con --exif: crea una copia sin metadatos con mat2 (el original nunca se modifica)")
    parser.add_argument("--harvester", metavar="DOMINIO",
                        help="theHarvester: emails, hosts, IPs y ASNs publicos de un dominio (PDF)")
    parser.add_argument("--harvester-sources", metavar="FUENTES",
                        help=f"fuentes para --harvester separadas por comas (por defecto: {HARVESTER_DEFAULT_SOURCES})")
    parser.add_argument("--ip", metavar="IP_O_DOMINIO",
                        help="IP Geolocation: ubicacion aproximada, ISP/ASN y DNS inverso de una IP o dominio (PDF)")
    parser.add_argument("--no-anim", action="store_true",
                        help="no muestra la animacion de inicio del menu interactivo")
    pdf_group = parser.add_mutually_exclusive_group()
    pdf_group.add_argument("--pdf", dest="pdf", action="store_true", default=None,
                           help="genera el reporte PDF sin preguntar (en cazador-resultados/)")
    pdf_group.add_argument("--no-pdf", dest="pdf", action="store_false",
                           help="no genera PDF ni pregunta; muestra los resultados en pantalla")
    parser.add_argument("--set-veriphone-key", action="store_true",
                        help="pide (entrada oculta) y guarda o borra la clave de Veriphone en la configuracion local")
    parser.add_argument("--no-open", action="store_true",
                        help="no abre automaticamente el reporte PDF al terminar")
    parser.add_argument("--anim", action="store_true",
                        help="muestra la animacion de inicio una vez y sale")
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    args = build_parser().parse_args(argv)
    global AUTO_INSTALL
    AUTO_INSTALL = not args.no_auto_install
    global AUTO_OPEN
    AUTO_OPEN = not args.no_open
    global PDF_CHOICE
    PDF_CHOICE = args.pdf
    try:
        if args.set_veriphone_key:
            maybe_prompt_veriphone_key_once(force=True)
            return 0
        if args.anim:
            play_hunter_animation()
            return 0
        if args.telegram is not None:
            return 0 if run_telegram(args.telegram) else 1
        if args.whatsapp is not None:
            return 0 if run_whatsapp(args.whatsapp) else 1
        if args.phoneinfoga is not None:
            return 0 if run_phoneinfoga(args.phoneinfoga) else 1
        if args.phone is not None:
            return 0 if phone_lookup(args.phone) is not None else 1
        if args.user_scanner_email is not None:
            return 0 if user_scanner_lookup(args.user_scanner_email, mode="email") else 1
        if args.user_scanner_user is not None:
            return 0 if user_scanner_lookup(args.user_scanner_user, mode="username") else 1
        if args.ignorant is not None:
            return 0 if ignorant_lookup(args.ignorant) else 1
        if args.pivot is not None:
            return 0 if email_pivot(args.pivot) else 1
        if args.image is not None:
            return 0 if image_recon(args.image, source_type=args.image_type) else 1
        if args.whois is not None:
            return 0 if whois_lookup(args.whois) else 1
        if args.exif is not None:
            return 0 if exif_lookup(args.exif, clean=args.clean) else 1
        if args.clean:
            print("[!] --clean solo se usa junto con --exif ARCHIVO.")
            return 2
        if args.harvester is not None:
            return 0 if harvester_lookup(args.harvester, args.harvester_sources) else 1
        if args.harvester_sources is not None:
            print("[!] --harvester-sources solo se usa junto con --harvester DOMINIO.")
            return 2
        if args.ip is not None:
            return 0 if ip_lookup(args.ip) else 1
        # Sin opciones o con --menu: menu interactivo
        if should_play_animation(args.no_anim):
            play_hunter_animation()
        return text_menu()
    except (EOFError, KeyboardInterrupt):
        print("\nFinalizado.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
