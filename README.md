# CazadorRecon v21.0

**Kit OSINT para Termux y Linux** - Limpio, organizado y con TikTok OSINT

> Usa estas herramientas solo con fines legitimos y respetando la privacidad y las leyes aplicables.

## Instalación

### Termux (Android)

```bash
pkg update && pkg install -y python git
git clone https://github.com/CazadorRecon/CazadorRecon-Termux.git
cd CazadorRecon-Termux
python cazadorrecon.py

# Herramientas externas: se instalan solas la primera vez que eliges la opcion.
# Instalacion manual opcional:
# pip install sherlock-project maigret holehe
# pkg install httrack
```

### Linux (Debian/Ubuntu y similares)

```bash
sudo apt update && sudo apt install -y python3 python3-venv git
git clone https://github.com/CazadorRecon/CazadorRecon-Termux.git
cd CazadorRecon-Termux
python3 cazadorrecon.py

# Herramientas externas: se instalan solas la primera vez que eliges la opcion.
# Instalacion manual opcional:
# pip install sherlock-project maigret holehe
```

No hace falta ejecutar `pip install` antes: basta con `git clone` y abrir el programa. `requirements.txt` queda disponible para instalar las dependencias de Python (`requests`, `phonenumbers`, `holehe`) manualmente si se prefiere (`pip install -r requirements.txt`).
(`holehe` tambien se usa como comando externo desde el menu.)

## Instalación automática de herramientas

Al elegir una opcion del menu cuya herramienta falte, CazadorRecon la instala sola y luego ejecuta la opcion:

- **Sherlock, Maigret, Holehe:** `pip install sherlock-project|maigret|holehe`, mostrando `[*] Instalando dependencias para '<tool>'...`.
  - Se usa el pip del Python actual si puede instalar paquetes (entorno virtual, Termux).
  - Si el Python del sistema no tiene pip o bloquea instalaciones (Debian/Ubuntu, PEP 668), CazadorRecon crea solo el entorno local `./.venv` junto al script, instala ahi y encuentra esas herramientas y librerias despues. Por eso en Linux se recomienda tener `python3-venv`.
  - En Termux, si `python -m venv` no esta disponible, instala `python`.
- **HTTrack:** Termux `pkg install -y httrack`; Debian/Ubuntu `apt-get install -y httrack` (con `sudo -n` si no eres root); macOS `brew install httrack`.
- **Info de Telefono:** si falta `phonenumbers`, se instala con `pip` y se reintenta.
- **PhoneInfoga:** descarga la ultima version desde [GitHub releases](https://github.com/sundowndev/phoneinfoga/releases) (archivo `.tar.gz` para tu sistema y arquitectura), verifica el SHA256 contra `phoneinfoga_checksums.txt`, extrae solo el binario `phoneinfoga` a `bin/` junto al script y comprueba que se ejecuta. PhoneInfoga v2 es un binario de Go, no un paquete de pip.

Tambien encuentra herramientas instaladas dentro de `.venv/bin` aunque ejecutes `.venv/bin/python cazadorrecon.py` sin activar el entorno.

Si la instalacion falla (sin internet, sin permisos de administrador, sin gestor de paquetes), se muestra el comando manual y se vuelve al menu sin errores.

Para desactivar la instalacion automatica:

```bash
python cazadorrecon.py --no-auto-install
```

## Uso

```bash
python cazadorrecon.py            # abre el menu interactivo
python cazadorrecon.py --menu     # abre el menu interactivo
python cazadorrecon.py --phone +12025550123   # info de un telefono sin abrir el menu
python cazadorrecon.py --phoneinfoga +12025550123   # escaneo con PhoneInfoga
python cazadorrecon.py --version
python cazadorrecon.py --help
python cazadorrecon.py --no-auto-install   # no instala herramientas faltantes automaticamente
```

En el menu interactivo, `Ctrl+C` o el fin de la entrada (EOF) cierran el programa limpiamente.

## Herramientas en el menú

| Opcion | Herramienta | Estado | Resultados |
|---|---|---|---|
| 1 | Sherlock | Se instala solo si falta (`sherlock`) | `results/sherlock/` |
| 2 | Maigret | Se instala solo si falta (`maigret`) | `results/maigret/` |
| 3 | Holehe (email) | Se instala solo si falta (`holehe`) | `results/holehe/` |
| 4 | WhatsApp OSINT | En desarrollo / pendiente | - |
| 5 | Telegram OSINT | En desarrollo / pendiente | - |
| 6 | TikTok OSINT | Genera y guarda la URL del perfil | `results/tiktok/` |
| 7 | Web Downloader (HTTrack) | Se instala solo si falta (`httrack`) | `results/websites/` |
| 8 | Info de Telefono | Integrado (`phonenumbers`, se instala solo si falta) | `results/phone/` |
| 9 | PhoneInfoga | Se instala solo si falta (descarga a `bin/`) | `results/phoneinfoga/` |
| 10 | Salir | - | - |

> Nota: en v21.0 se agrego Holehe como opcion 3, por lo que las opciones 3-8 anteriores se desplazaron un lugar. Despues se agrego PhoneInfoga como opcion 9 y Salir paso a 10.

## Pruebas

Las pruebas usan solo `unittest` de la biblioteca estandar (sin dependencias extra, funciona en Termux):

```bash
python -m unittest discover -s tests -v
```

## Notas del proyecto

Ver [NOTES.md](NOTES.md) para los cambios de esta actualizacion, limitaciones conocidas y el roadmap sugerido.

## PhoneInfoga

PhoneInfoga (v2) escanea un numero con `phoneinfoga scan -n <numero>`. Sin claves de API funcionan:

- `local`: formato local, E164, internacional y pais (sin conexion).
- `googlesearch`: genera enlaces de busqueda de Google (dorks) para abrir manualmente.
- `ovh`: consulta la API publica de OVH Telecom (solo algunos rangos de Francia, Belgica, Espana, Reino Unido y Suiza).

Requieren claves de API en variables de entorno / `.env`: `numverify` (`NUMVERIFY_API_KEY`) y `googlecse` (`GOOGLECSE_CX`, `GOOGLE_API_KEY`). Sin ellas simplemente no aparecen en los resultados.

Termux: los binarios publicados para Linux estan enlazados estaticamente (no dependen de glibc), pero no se probo en un Android real. Si el binario no se ejecuta, una alternativa es `pkg install golang && go install github.com/sundowndev/phoneinfoga/v2@latest`.

## Otras herramientas recomendadas


### theHarvester
```bash
pip install theHarvester
```

### Ignorant
```bash
pip install ignorant
```

### SocialScan
```bash
pip install socialscan
```

### ExifTool
```bash
pkg install exiftool
```

### Recon-ng
```bash
pkg install recon-ng
```

> Maltego no es práctico en Termux.
