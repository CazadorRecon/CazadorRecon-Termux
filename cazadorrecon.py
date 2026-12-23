#!/usr/bin/env python3
"""
CazadorRecon v21.0 - Kit OSINT para Termux y Linux
Sherlock, Maigret, Holehe, WhatsApp, Telegram, TikTok, HTTrack, Info de Telefono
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
]

# Binarios descargados por CazadorRecon (p. ej. PhoneInfoga).
LOCAL_BIN_DIR = SCRIPT_DIR / "bin"

PROXIES_FILE = SCRIPT_DIR / "proxies.txt"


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


def _venv_python(venv_dir):
    venv_dir = Path(venv_dir)
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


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
    """True si el Python del sistema bloquea 'pip install' (PEP 668, p. ej. Debian/Ubuntu)."""
    if _in_venv():
        return False
    import sysconfig
    for key in ("stdlib", "platstdlib"):
        path = sysconfig.get_path(key)
        if path and (Path(path) / "EXTERNALLY-MANAGED").exists():
            return True
    return False


def get_pip_python():
    """
    Devuelve la ruta del interprete cuyo pip se usara para instalar dependencias.
    - Si el Python actual tiene pip y puede instalar (venv, Termux, etc.), se usa ese.
    - Si no (sin pip, o Python del sistema 'externally managed'), se usa/crea
      el entorno ./.venv junto al script. Devuelve None si no se puede preparar.
    """
    global _VENV_FAILED
    if _pip_usable(sys.executable) and not _externally_managed():
        return sys.executable

    vpy = _venv_python(PROJECT_VENV)
    if not (vpy.exists() and _pip_usable(vpy)):
        if _VENV_FAILED:
            return None
        print(f"[*] Preparando entorno local en {PROJECT_VENV} ...", flush=True)
        try:
            rc = subprocess.run([sys.executable, "-m", "venv", str(PROJECT_VENV)], check=False).returncode
        except OSError:
            rc = -1
        if rc != 0 or not (vpy.exists() and _pip_usable(vpy)):
            _VENV_FAILED = True
            print("[!] No se pudo crear el entorno .venv. En Debian/Ubuntu instala: sudo apt install python3-venv")
            return None
    add_project_venv_to_path()
    return str(vpy)


def pip_install(package):
    """Instala un paquete pip en el entorno adecuado. Devuelve el codigo de salida."""
    python = get_pip_python()
    if python is None:
        return -1
    rc = _run_install([python, "-m", "pip", "install", package])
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


def username_search(tool, username):
    """Sherlock / Maigret: busqueda de username, resultados en results/<tool>/."""
    username = (username or "").strip()
    if not username:
        print("[!] El username no puede estar vacio.")
        return False
    out_dir = ensure_results_dir(tool)
    args = [username, "--timeout", "15", "--folderoutput", str(out_dir)]
    print(f"\n[+] Ejecutando {tool} para: {username}", flush=True)
    rc = run_external(tool, args)
    return report_result(tool, rc, out_dir)


def holehe_lookup(email):
    """Holehe: comprueba en que sitios esta registrado un email."""
    email = (email or "").strip()
    if not email or "@" not in email:
        print("[!] Ingresa un correo electronico valido.")
        return False
    out_dir = ensure_results_dir("holehe")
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
    return report_result("holehe", 0, path)


def web_downloader(url=None, folder_name=None):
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
    return True


# ---------------------------------------------------------------------------
# Modulos propios
# ---------------------------------------------------------------------------

def whatsapp_osint(phone=None):
    if phone is None:
        phone = input("Telefono (+): ")
    print("[!] En desarrollo / pendiente: la funcion de WhatsApp OSINT aun no esta implementada.")
    return False


def telegram_osint(user=None):
    if user is None:
        user = input("Usuario Telegram: ")
    print("[!] En desarrollo / pendiente: la funcion de Telegram OSINT aun no esta implementada.")
    return False


def tiktok_osint(username=None):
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
    return path


def phone_lookup(phone, save=True):
    """
    Info de telefono usando phonenumbers directamente (sin shell).
    Devuelve un dict con los datos, o None si el numero no es valido.
    """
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

    try:
        parsed = phonenumbers.parse(raw, None)
    except phonenumbers.NumberParseException as e:
        print(f"[!] Numero no valido: '{raw}'.")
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

    if save:
        content = "Info de Telefono - CazadorRecon v" + VERSION + "\n"
        content += f"Fecha: {datetime.now().isoformat(timespec='seconds')}\n"
        for key, value in info.items():
            content += f"{key}: {value}\n"
        path = save_text("phone", f"{sanitize_filename(info['e164'], 'telefono')}_{timestamp()}.txt", content)
        info["archivo"] = str(path)
        print(f"[+] Resultado guardado en: {path}")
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


def normalize_phone_arg(phone):
    """
    Valida un numero para pasarlo como argumento. Devuelve el numero limpio
    (solo '+' inicial y digitos) o None si no es valido o parece una opcion/inyeccion.
    """
    raw = (phone or "").strip()
    if not raw or raw.startswith("-"):
        return None
    if not re.fullmatch(r"\+?[0-9\s().\-]+", raw):
        return None
    cleaned = ("+" if raw.startswith("+") else "") + re.sub(r"\D", "", raw)
    digits = cleaned.lstrip("+")
    if not (5 <= len(digits) <= 15):
        return None
    return cleaned


def run_phoneinfoga(phone=None):
    """Ejecuta 'phoneinfoga scan -n <numero>' y guarda la salida en results/phoneinfoga/."""
    if phone is None:
        phone = input("Telefono (formato internacional, ej. +12025550123): ")
    number = normalize_phone_arg(phone)
    if number is None:
        print(f"[!] Numero no valido: '{(phone or '').strip()}'.")
        print("[i] Usa formato internacional con codigo de pais, por ejemplo: +12025550123")
        return False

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
    path = save_text("phoneinfoga", f"{sanitize_filename(number, 'telefono')}_{timestamp()}.txt", output)
    return report_result("phoneinfoga", 0, path)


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
    ("10", "Salir"),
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
        choice = input("\nOpcion (1-10): ").strip()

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
            phone_lookup(input("Telefono (formato internacional, ej. +12025550123): "))
        elif choice == "9":
            run_phoneinfoga()
        elif choice == "10":
            print("Finalizado.")
            return 0
        else:
            print("[!] Opcion no valida. Elige un numero del 1 al 10.")
        print()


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
                        help="muestra informacion de un telefono (formato internacional, ej. +12025550123)")
    parser.add_argument("--phoneinfoga", metavar="NUMERO",
                        help="escanea un telefono con PhoneInfoga (se instala solo si falta)")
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
    try:
        if args.phoneinfoga is not None:
            return 0 if run_phoneinfoga(args.phoneinfoga) else 1
        if args.phone is not None:
            return 0 if phone_lookup(args.phone) is not None else 1
        # Sin opciones o con --menu: menu interactivo
        return text_menu()
    except (EOFError, KeyboardInterrupt):
        print("\nFinalizado.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
