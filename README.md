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

### Kali NetHunter (Android) y sistemas sin `python3-venv`

En Kali Rolling, `sudo apt install python3-venv` puede fallar porque intenta actualizar `python3` a una version menor mas nueva. Instala el paquete de **tu** version de Python (mira `python3 --version`):

```bash
sudo apt install -y python3.13-venv     # cambia 3.13 por tu version (python3.X-venv)
# alternativas:
sudo apt install -y python3-pip         # permite `pip install --user`
sudo apt install -y virtualenv
```

Si falta `ensurepip` (el paquete `python3.X-venv`) y no se puede crear `./.venv`, CazadorRecon prueba en orden:

1. Crear `./.venv` con `virtualenv`, si el comando `virtualenv` existe.
2. Usar el pip del Python del sistema con `pip install --user` (agrega `--break-system-packages` si el sistema aplica PEP 668). Los ejecutables instalados asi quedan en `~/.local/bin`, y CazadorRecon los encuentra aunque esa carpeta no este en el `PATH`.
3. Si nada de eso esta disponible, borra el `./.venv` a medias y muestra `sudo apt install python3.X-venv` con tu version exacta, sin imprimir `[OK]`.

No hace falta ejecutar `pip install` antes: basta con `git clone` y abrir el programa. `requirements.txt` queda disponible para instalar las dependencias de Python (`requests`, `phonenumbers`, `holehe`) manualmente si se prefiere (`pip install -r requirements.txt`).
(`holehe` tambien se usa como comando externo desde el menu.)

## Instalación automática de herramientas

Al elegir una opcion del menu cuya herramienta falte, CazadorRecon la instala sola y luego ejecuta la opcion:

- **Sherlock, Maigret, Holehe:** `pip install sherlock-project|maigret|holehe`, mostrando `[*] Instalando dependencias para '<tool>'...`.
  - Se usa el pip del Python actual si puede instalar paquetes (entorno virtual, Termux).
  - Si el Python del sistema no tiene pip o bloquea instalaciones (Debian/Ubuntu, PEP 668), CazadorRecon crea solo el entorno local `./.venv` junto al script, instala ahi y encuentra esas herramientas y librerias despues. Por eso en Linux se recomienda tener `python3-venv`.
  - Si `python -m venv` falla (por ejemplo, falta `ensurepip` porque no esta `python3.X-venv`), prueba `virtualenv` y despues `pip install --user` con el pip del sistema. Ver la seccion de Kali NetHunter mas arriba.
  - En Termux, si `python -m venv` no esta disponible, instala `python`.
- **HTTrack:** Termux `pkg install -y httrack`; Debian/Ubuntu `apt-get install -y httrack` (con `sudo -n` si no eres root); macOS `brew install httrack`.
- **Info de Telefono:** si falta `phonenumbers`, se instala con `pip` y se reintenta.
- **PhoneInfoga:** descarga la ultima version desde [GitHub releases](https://github.com/sundowndev/phoneinfoga/releases) (archivo `.tar.gz` para tu sistema y arquitectura), verifica el SHA256 contra `phoneinfoga_checksums.txt`, extrae solo el binario `phoneinfoga` a `bin/` junto al script y comprueba que se ejecuta. PhoneInfoga v2 es un binario de Go, no un paquete de pip.

Tambien encuentra herramientas instaladas dentro de `.venv/bin` aunque ejecutes `.venv/bin/python cazadorrecon.py` sin activar el entorno. Tambien busca en `~/.local/bin` (instalaciones con `pip install --user`).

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
python cazadorrecon.py --telegram telegram          # Telegram OSINT (usuario, @usuario o https://t.me/usuario)
python cazadorrecon.py --whatsapp +12025550123      # WhatsApp OSINT (datos del numero y enlaces wa.me)
# Si omites el "+" (ej. 12025550123), se agrega automaticamente en --phone, --whatsapp y --phoneinfoga.
python cazadorrecon.py --anim                       # muestra la animacion de inicio una vez y sale
python cazadorrecon.py --no-anim                    # abre el menu sin la animacion de inicio
python cazadorrecon.py --version
python cazadorrecon.py --help
python cazadorrecon.py --no-auto-install   # no instala herramientas faltantes automaticamente
python cazadorrecon.py --no-open           # no abre automaticamente el PDF de Sherlock o Holehe
```

En el menu interactivo, `Ctrl+C` o el fin de la entrada (EOF) cierran el programa limpiamente.

## Herramientas en el menú

| Opcion | Herramienta | Estado | Resultados |
|---|---|---|---|
| 1 | Sherlock | Se instala solo si falta (`sherlock`) | `results/sherlock/<username>.txt` y reporte `<username>.pdf` |
| 2 | Maigret | Se instala solo si falta (`maigret`) | `results/maigret/` |
| 3 | Holehe (email) | Se instala solo si falta (`holehe`) | `results/holehe/<email>_<fecha>.txt` y reporte `<email>_<fecha>.pdf` |
| 4 | WhatsApp OSINT | Implementado (`phonenumbers` + enlaces `wa.me`; no confirma si el numero tiene cuenta) | `results/whatsapp/` |
| 5 | Telegram OSINT | Implementado (perfil publico `t.me/<usuario>`, solo biblioteca estandar) | `results/telegram/` |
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

## Animacion de inicio

Al abrir el menu interactivo (`python cazadorrecon.py` o `--menu`) se muestra una animacion ASCII de un cazador que apunta y le dispara a un ave, y al final aparece el banner `CazadorRecon v21.0`. Dura unos 2 segundos, tiene 12 cuadros y mide como maximo 56 columnas, para que se vea bien en Termux.

- Solo se reproduce si la entrada y la salida son una terminal interactiva.
- `Ctrl+C` durante la animacion la salta y abre el menu.
- `--no-anim` la desactiva; `--anim` la muestra una vez y sale.
- No se muestra con `--help`, `--version` ni con los flags directos (`--phone`, `--phoneinfoga`, `--telegram`, `--whatsapp`), ni cuando la salida se redirige o se usa en tuberias.

## Telegram OSINT (opcion 5)

Acepta `usuario`, `@usuario` o `https://t.me/usuario` (4-32 caracteres: letras, numeros y guion bajo). Consulta la pagina publica `https://t.me/<usuario>` con la biblioteca estandar de Python (no necesita instalar nada) y muestra estado, tipo aproximado (canal, grupo, bot o usuario), nombre, descripcion, suscriptores/miembros, URL e imagen. Si `t.me` muestra la pagina generica "Telegram: Contact @...", se informa "No encontrado o sin perfil publico": el usuario puede no existir, estar sin reclamar o no tener pagina publica. El reporte se guarda en `results/telegram/`.

## WhatsApp OSINT (opcion 4)

Valida el numero con `phonenumbers` (se instala solo si falta) y muestra E.164, formato internacional en digitos, pais/region, ubicacion, operadora, tipo de linea, validez y zona horaria. Genera los enlaces `https://wa.me/<digitos>` y `https://api.whatsapp.com/send?phone=<digitos>` para verificarlo manualmente, y consulta la pagina publica de `api.whatsapp.com` solo para mostrar su codigo HTTP y titulo. Esa pagina responde igual para cualquier numero, por eso el estado siempre aparece como **NO VERIFICADO**: WhatsApp no confirma publicamente si un numero tiene cuenta sin sesion autenticada o API oficial/de terceros. El reporte se guarda en `results/whatsapp/`.

## Reporte PDF de Sherlock (opcion 1)

Cuando Sherlock termina correctamente, CazadorRecon lee `results/sherlock/<username>.txt`, genera `results/sherlock/<username>.pdf` junto a el y muestra `[OK] Reporte PDF guardado en: <ruta>`. El PDF se crea solo con la biblioteca estandar de Python (PDF 1.4, sin reportlab ni fpdf), asi que funciona en Termux y Kali NetHunter sin instalar nada extra.

- Encabezado: `CazadorRecon v21.0 - Reporte Sherlock`, username, fecha y hora, y total de sitios encontrados.
- Cada URL encontrada aparece en su propia linea (las muy largas se parten) como enlace clicable. La linea final de resumen de Sherlock (`Total Websites Username Detected On : N`) no se cuenta.
- Si hay muchos resultados se agregan paginas automaticamente, con `Pagina X de Y` al pie.
- Sin resultados: `No se encontraron perfiles publicos para este usuario.`
- Si Sherlock termina con error no se genera ni se abre ningun PDF.
- Sherlock se ejecuta con `--txt` porque desde la version 0.16 no guarda el `.txt` por defecto.

Apertura automatica: solo si la salida es una terminal interactiva y no se uso `--no-open` ni `CAZADOR_NO_OPEN=1`. Se usa `termux-open` si existe (Termux); si no, `xdg-open` solo cuando hay entorno grafico (`DISPLAY` o `WAYLAND_DISPLAY`); en macOS `open` y en Windows el visor por defecto. Se lanza en segundo plano, sin bloquear el menu. En una terminal sin visor (por ejemplo Kali NetHunter sin pantalla) se muestra la ruta del PDF y, en Android, como abrirlo desde Termux con `termux-open <ruta>` o copiarlo a `/sdcard/Download/`.

## Reporte PDF de Holehe (opcion 3)

Cuando Holehe termina correctamente, CazadorRecon guarda su salida en `results/holehe/<email>_<fecha>.txt` (igual que antes), genera `results/holehe/<email>_<fecha>.pdf` junto a el y muestra `[+] PDF guardado en: <ruta>`. Usa el mismo generador PDF 1.4 sin dependencias que Sherlock.

- Encabezado: `CazadorRecon v21.0 - Reporte Holehe`, email, fecha y hora, y conteos: encontradas `[+]`, no encontradas `[-]`, limite o error `[x]` y total de sitios revisados.
- Primero aparecen los **sitios encontrados `[+]`** (con los datos de recuperacion que muestre Holehe), luego los de limite o error `[x]` si hay alguno, y al final los no encontrados `[-]` en una lista compacta de varias columnas.
- Cada nombre de sitio que es un dominio real (p. ej. `twitter.com`) es un enlace clicable a `https://<dominio>`; cualquier otro texto se muestra sin enlace.
- Sin resultados `[+]`: `No se encontraron cuentas registradas con este email.`
- Si Holehe termina con error no se guarda nada. Si falla la generacion del PDF se muestra un aviso `[!]` y el `.txt` se conserva.
- La apertura automatica sigue las mismas reglas que en Sherlock (`--no-open`, `CAZADOR_NO_OPEN=1`, solo en terminal interactiva, `termux-open` / `xdg-open` / `open`).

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
