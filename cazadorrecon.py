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
    "tiktok", "websites", "phone",
]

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
    "httrack": "Termux: pkg install httrack | Debian/Ubuntu: sudo apt install httrack",
}


def find_binary(name):
    """Busca un ejecutable en PATH y, si no esta, junto al interprete actual (venv)."""
    found = shutil.which(name)
    if found:
        return found
    candidate = Path(sys.executable).parent / name
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return None


def run_external(name, args, cwd=None):
    """
    Ejecuta una herramienta externa SIN shell.
    Devuelve el codigo de salida, o None si la herramienta no esta instalada.
    """
    binary = find_binary(name)
    if not binary:
        print(f"[!] '{name}' no esta instalado o no esta en el PATH.")
        print(f"[i] Instalalo con: {TOOLS.get(name, 'consulta la documentacion de ' + name)}")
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
    binary = find_binary("holehe")
    if not binary:
        run_external("holehe", [])  # imprime el aviso de instalacion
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
    try:
        import phonenumbers
        from phonenumbers import carrier, geocoder, timezone
    except ImportError:
        print("[!] Falta la libreria 'phonenumbers'. Instalala con: pip install phonenumbers")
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
    ("9", "Salir"),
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
        choice = input("\nOpcion (1-9): ").strip()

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
            print("Finalizado.")
            return 0
        else:
            print("[!] Opcion no valida. Elige un numero del 1 al 9.")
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
    parser.add_argument("--phone", metavar="NUMERO",
                        help="muestra informacion de un telefono (formato internacional, ej. +12025550123)")
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    args = build_parser().parse_args(argv)
    try:
        if args.phone is not None:
            return 0 if phone_lookup(args.phone) is not None else 1
        # Sin opciones o con --menu: menu interactivo
        return text_menu()
    except (EOFError, KeyboardInterrupt):
        print("\nFinalizado.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
