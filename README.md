![CazadorRecon](assets/banner.jpg)

# CazadorRecon v21.0

**Kit OSINT para Termux y Linux** - Limpio, organizado y con TikTok OSINT

> Usa estas herramientas solo con fines legitimos y respetando la privacidad y las leyes aplicables.

## Capturas

![Menu principal de CazadorRecon](assets/menu-preview.png)

*Menu principal: animacion final con el logo de CazadorRecon v21.0 y las 18 opciones.*

![Opcion 8: Info de Telefono](assets/phone-preview.png)

*Opcion 8 (Info de Telefono) con el numero de ejemplo +12025550123: primero pide la clave opcional de Veriphone (entrada oculta; Enter para omitir), luego muestra los datos de phonenumbers, el enlace a Spy Dialer y la pregunta del PDF.*

![Opcion 17: IP Geolocation](assets/ip-geo-preview.png)

*Opcion 17 (IP Geolocation / Recon) con la IP publica de ejemplo 8.8.8.8: pais, region, ciudad aproximada, ISP/ASN y enlace al mapa.*

## Aviso legal y uso responsable / Legal Disclaimer

**Español:**
CazadorRecon fue creado únicamente con fines educativos, de aprendizaje, investigación legítima de seguridad y OSINT usando información pública. **No está diseñado ni autorizado** para hackear, acceder sin permiso a cuentas o sistemas, acosar, hacer doxxing, cometer fraude ni dañar dispositivos o servicios.

Al descargar, ejecutar o modificar esta herramienta, aceptas que **eres el único responsable** de cumplir con las leyes locales, estatales, nacionales e internacionales aplicables, así como con los términos de servicio de cualquier plataforma externa. El creador y los colaboradores **no asumen ninguna responsabilidad** por el uso indebido, daños o consecuencias legales derivadas del uso que terceros le den al software. Este proyecto se distribuye "tal cual" bajo la licencia [GNU GPLv3](LICENSE) (ver Secciones 15–17).

**English:**
CazadorRecon is created strictly for educational purposes, learning, authorized security research, and legitimate OSINT using publicly available information. It is **not intended or authorized** for hacking, unauthorized access, harassment, doxxing, fraud, or damaging any device or service.

By downloading, running, or modifying this tool, you agree that **you are solely responsible** for complying with all applicable local, state, federal, and international laws and the terms of service of any external platform. The creator and contributors **assume no responsibility or liability** for misuse, damages, or legal consequences resulting from how others use this software. This project is provided "as is" under the [GNU GPLv3](LICENSE) license (see Sections 15–17).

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
# Si omites el "+" (ej. 12025550123), se agrega automaticamente en --phone, --whatsapp, --phoneinfoga y --ignorant.
python cazadorrecon.py --user-scanner-email user@example.com --no-open   # User Scanner por correo (PDF)
python cazadorrecon.py --user-scanner-user octocat --no-open            # User Scanner por usuario (PDF)
python cazadorrecon.py --ignorant 12025550123 --no-open                # Ignorant: telefono en Amazon/Instagram/Snapchat (PDF)
python cazadorrecon.py --pivot user@example.com --no-open              # Pivote correo -> usuario + Gravatar (PDF)
python cazadorrecon.py --image octocat --image-type github --no-open    # Imagen de perfil + busqueda inversa (PDF)
python cazadorrecon.py --image ./foto_whatsapp.jpg --no-open            # Busqueda inversa de una foto local
python cazadorrecon.py --whois example.com --no-open                    # WHOIS / RDAP de un dominio (PDF)
python cazadorrecon.py --exif ./foto.jpg --no-open                      # ExifTool: metadatos de una foto (PDF)
python cazadorrecon.py --exif ./foto.jpg --clean --no-open              # Ademas crea una copia sin metadatos con mat2
python cazadorrecon.py --harvester example.com --no-open                # theHarvester: OSINT de dominio (PDF)
python cazadorrecon.py --harvester example.com --harvester-sources crtsh,certspotter --no-open
python cazadorrecon.py --ip 8.8.8.8 --no-open                           # IP Geolocation de una IP o dominio (PDF)
python cazadorrecon.py --anim                       # muestra la animacion de inicio una vez y sale
python cazadorrecon.py --no-anim                    # abre el menu sin la animacion de inicio
python cazadorrecon.py --version
python cazadorrecon.py --help
python cazadorrecon.py --no-auto-install   # no instala herramientas faltantes automaticamente
python cazadorrecon.py --no-open           # no abre automaticamente el reporte PDF
python cazadorrecon.py --ip 8.8.8.8 --pdf  # genera el PDF sin preguntar
python cazadorrecon.py --ip 8.8.8.8 --no-pdf  # no genera PDF; muestra los resultados en pantalla
```

En el menu interactivo, `Ctrl+C` o el fin de la entrada (EOF) cierran el programa limpiamente.

## Herramientas en el menú

| Opcion | Herramienta | Estado | Resultados |
|---|---|---|---|
| 1 | Sherlock | Se instala solo si falta (`sherlock`) | `results/sherlock/<username>.txt` | PDF opcional: `cazador-resultados/` |
| 2 | Maigret | Se instala solo si falta (`maigret`) | `results/maigret/` | PDF opcional: `cazador-resultados/` |
| 3 | Holehe (email) | Se instala solo si falta (`holehe`) | `results/holehe/<email>_<fecha>.txt` | PDF opcional: `cazador-resultados/` |
| 4 | WhatsApp OSINT | Implementado (`phonenumbers` + enlaces `wa.me`; no confirma si el numero tiene cuenta) | `results/whatsapp/` | PDF opcional: `cazador-resultados/` |
| 5 | Telegram OSINT | Implementado (perfil publico `t.me/<usuario>`, solo biblioteca estandar) | `results/telegram/` | PDF opcional: `cazador-resultados/` |
| 6 | TikTok OSINT | Genera y guarda la URL del perfil | `results/tiktok/` | PDF opcional: `cazador-resultados/` |
| 7 | Web Downloader (HTTrack) | Se instala solo si falta (`httrack`) | `results/websites/` | PDF opcional: `cazador-resultados/` |
| 8 | Info de Telefono | Integrado (`phonenumbers`, se instala solo si falta) | `results/phone/` | PDF opcional: `cazador-resultados/` |
| 9 | PhoneInfoga | Se instala solo si falta (descarga a `bin/`) | `results/phoneinfoga/` | PDF opcional: `cazador-resultados/` |
| 10 | User Scanner (Email / Usuario) | Se instala solo si falta (`user-scanner`) | `results/user_scanner/<objetivo>_<email\|username>_<fecha>.txt`, `.json` | PDF opcional: `cazador-resultados/` |
| 11 | Ignorant (Telefono en IG/Snap/Amazon) | Se instala solo si falta (`ignorant`, `phonenumbers`) | `results/ignorant/<digitos>_<fecha>.txt` | PDF opcional: `cazador-resultados/` |
| 12 | Pivote Correo -> Usuario (+ Gravatar) | Integrado (solo biblioteca estandar) | `results/pivot/<email>_<fecha>.txt` | PDF opcional: `cazador-resultados/` |
| 13 | Imagen de Perfil + Busqueda Inversa | Integrado (solo biblioteca estandar; SerpApi opcional con `SERPAPI_API_KEY`) | `results/images/<fuente>_<fecha>.<ext>`, `.txt` | PDF opcional: `cazador-resultados/` |
| 14 | WHOIS / Reconocimiento de Dominio | `whois` se instala solo si falta; respaldo RDAP por HTTPS sin instalar nada | `results/whois/<dominio>_<fecha>.txt`, `.json` (si se uso RDAP) | PDF opcional: `cazador-resultados/` |
| 15 | ExifTool (Metadatos de Archivos / Fotos) | `exiftool` se instala solo si falta; `--clean` usa `mat2` | `results/exif/<archivo>_<fecha>.txt` | PDF opcional: `cazador-resultados/` |
| 16 | theHarvester (OSINT de Dominio) | Se instala solo si falta (`theharvester` de apt en Kali o desde GitHub) | `results/harvester/<dominio_con_guiones_bajos>_<fecha>.txt`, `.json`, `.xml` | PDF opcional: `cazador-resultados/` |
| 17 | IP Geolocation / Recon | Integrado (solo biblioteca estandar; ipwho.is / ipinfo.io sin clave) | `results/ip/<ip_o_dominio>_<fecha>.txt`, `.json` | PDF opcional: `cazador-resultados/` |
| 18 | Salir | - | - |

> Nota: en v21.0 se agrego Holehe como opcion 3, por lo que las opciones 3-8 anteriores se desplazaron un lugar. Despues se agrego PhoneInfoga como opcion 9 y Salir paso a 10. Luego se agregaron User Scanner (10), Ignorant (11) y Pivote Correo -> Usuario (12), y Salir paso a 13. Despues se agrego Imagen de Perfil + Busqueda Inversa (13) y Salir paso a 14; las opciones 1-12 no cambiaron. Luego se agregaron WHOIS (14), ExifTool (15), theHarvester (16) e IP Geolocation (17), y Salir paso a 18; las opciones 1-13 no cambiaron.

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

## Veriphone (opcional) y enlace a Spy Dialer en Info de Telefono y PhoneInfoga

Las opciones **8 (Info de Telefono)** y **9 (PhoneInfoga)**, y los flags `--phone` y `--phoneinfoga`, agregan al final de sus resultados dos secciones extra. La salida propia de cada herramienta (`phonenumbers` en la opcion 8; `local` y `googlesearch` en PhoneInfoga) no cambia. Las secciones aparecen en pantalla, en el `.txt` de `results/phone/` o `results/phoneinfoga/` y en el PDF de `cazador-resultados/` cuando respondes `yes` o usas `--pdf`. Con `no` o `--no-pdf` no se crea PDF.

- **Veriphone (opcional):** si defines `VERIPHONE_API_KEY`, CazadorRecon hace la consulta estandar `GET https://api.veriphone.io/v3/verify?phone=<numero>` y muestra validez, pais, region/ciudad (`phone_region`), operador (`carrier`), tipo de linea (`phone_type`: movil, fijo, VoIP, gratuito...), zona horaria y formatos E.164, internacional y local. La clave se envia solo en la cabecera `Authorization: Bearer <clave>`, nunca en la URL, y nunca se imprime ni se guarda en `.txt` o PDF (se borra de cualquier mensaje de error).

```bash
export VERIPHONE_API_KEY="tu_clave"   # opcional: 1,000 consultas gratis al mes en https://veriphone.io, sin tarjeta
```

- **La clave se pregunta al usar la opcion 8 o la opcion 9 (no al abrir el menu):** el menu principal abre directo. Cuando ejecutas **8 Info de Telefono** o **9 PhoneInfoga** (o `--phone` / `--phoneinfoga`) en una terminal y no hay clave disponible, CazadorRecon te pide la clave de Veriphone **antes de pedirte el numero de telefono** (y antes de ejecutar `phonenumbers` o PhoneInfoga), con entrada oculta (lo que escribes o pegas no se ve). Pulsa Enter para omitir Veriphone esa vez.
  - Si escribes una clave, pregunta `Quieres guardar esta API key para no volver a escribirla? (yes/no):`.
    - **yes:** se guarda solo en tu dispositivo, en `~/.config/cazadorrecon/config.json` (o `$XDG_CONFIG_HOME/cazadorrecon/config.json` si defines `XDG_CONFIG_HOME`), **fuera de la carpeta de CazadorRecon**, asi que nunca se sube a GitHub. Carpeta `0700`, archivo `0600`, escritura atomica. Las siguientes veces no pregunta.
    - **no:** la clave se usa solo en memoria para esa consulta y no se guarda en disco; la proxima vez que uses la opcion 8 o 9 se vuelve a preguntar.
  - Si pulsas Enter, o cancelas con Ctrl+C, se omite Veriphone esa vez y se vuelve a preguntar la proxima vez.
  - Sin terminal (scripts, tuberias) nunca pregunta. WhatsApp (opcion 4) no pregunta.
  - Orden de prioridad: la variable `VERIPHONE_API_KEY` (si no esta vacia), luego la clave guardada. Si hay alguna de las dos, no se pregunta.
  - Para agregar, cambiar o borrar la clave guardada: `python cazadorrecon.py --set-veriphone-key`. Si ya hay una guardada, pulsar Enter la borra.

```bash
python cazadorrecon.py --set-veriphone-key   # agregar, cambiar o borrar la clave guardada
```

  Sin la clave, la seccion solo muestra ese consejo y no hace ninguna consulta. La consulta estandar indica el operador original del rango; el operador actual tras portabilidad (`mode=current`) es de pago en Veriphone y no se usa. Los errores (clave invalida HTTP 401, sin creditos HTTP 402, correo sin confirmar HTTP 403, HTTP 429, errores del servidor, tiempo de espera, respuesta no valida o numero no valido) se muestran con un aviso corto sin detener la herramienta.
- **Spy Dialer (enlace rapido):** para numeros `+1` seguidos de 10 digitos se muestra `https://www.spydialer.com/` junto al numero en formato `XXX-XXX-XXXX` para copiarlo y pegarlo en el buscador. El enlace no envia el numero solo. En el PDF el enlace es clicable. Spy Dialer es gratis, solo cubre EE. UU. y no tiene API oficial; CazadorRecon no consulta ni extrae datos de ese sitio. Para otros paises se indica en una linea que Spy Dialer solo cubre EE. UU.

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

Cuando Sherlock termina correctamente, CazadorRecon lee `results/sherlock/<username>.txt`, genera `cazador-resultados/sherlock_<username>_<fecha>.pdf` y muestra `[OK] Reporte PDF guardado en: <ruta>`. El PDF se crea solo con la biblioteca estandar de Python (PDF 1.4, sin reportlab ni fpdf), asi que funciona en Termux y Kali NetHunter sin instalar nada extra.

- Encabezado: `CazadorRecon v21.0 - Reporte Sherlock`, username, fecha y hora, y total de sitios encontrados.
- Cada URL encontrada aparece en su propia linea (las muy largas se parten) como enlace clicable. La linea final de resumen de Sherlock (`Total Websites Username Detected On : N`) no se cuenta.
- Si hay muchos resultados se agregan paginas automaticamente, con `Pagina X de Y` al pie.
- Sin resultados: `No se encontraron perfiles publicos para este usuario.`
- Si Sherlock termina con error no se genera ni se abre ningun PDF.
- Sherlock se ejecuta con `--txt` porque desde la version 0.16 no guarda el `.txt` por defecto.

Apertura automatica: solo si la salida es una terminal interactiva y no se uso `--no-open` ni `CAZADOR_NO_OPEN=1`. Se usa `termux-open` si existe (Termux); si no, `xdg-open` solo cuando hay entorno grafico (`DISPLAY` o `WAYLAND_DISPLAY`); en macOS `open` y en Windows el visor por defecto. Se lanza en segundo plano, sin bloquear el menu. En una terminal sin visor (por ejemplo Kali NetHunter sin pantalla) se muestra la ruta del PDF y, en Android, como abrirlo desde Termux con `termux-open <ruta>` o copiarlo a `/sdcard/Download/`.

## Reporte PDF de Holehe (opcion 3)

Cuando Holehe termina correctamente, CazadorRecon guarda su salida en `results/holehe/<email>_<fecha>.txt` (igual que antes), genera `cazador-resultados/holehe_<email>_<fecha>.pdf` y muestra `[+] PDF guardado en: <ruta>`. Usa el mismo generador PDF 1.4 sin dependencias que Sherlock.

- Encabezado: `CazadorRecon v21.0 - Reporte Holehe`, email, fecha y hora, y conteos: encontradas `[+]`, no encontradas `[-]`, limite o error `[x]` y total de sitios revisados.
- Primero aparecen los **sitios encontrados `[+]`** (con los datos de recuperacion que muestre Holehe), luego los de limite o error `[x]` si hay alguno, y al final los no encontrados `[-]` en una lista compacta de varias columnas.
- Cada nombre de sitio que es un dominio real (p. ej. `twitter.com`) es un enlace clicable a `https://<dominio>`; cualquier otro texto se muestra sin enlace.
- Sin resultados `[+]`: `No se encontraron cuentas registradas con este email.`
- Si Holehe termina con error no se guarda nada. Si falla la generacion del PDF se muestra un aviso `[!]` y el `.txt` se conserva.
- La apertura automatica sigue las mismas reglas que en Sherlock (`--no-open`, `CAZADOR_NO_OPEN=1`, solo en terminal interactiva, `termux-open` / `xdg-open` / `open`).

## User Scanner (opcion 10, `--user-scanner-email`, `--user-scanner-user`)

[user-scanner](https://github.com/kaifcodec/user-scanner) busca un **correo** (unos 220 modulos) o un **usuario** (unos 2550 modulos) y se instala solo la primera vez (`pip install user-scanner`). La opcion 10 pregunta si buscar por email (1) o usuario (2).

- Se ejecuta como `user-scanner -e <correo>` o `-u <usuario>` con `--all -v -f json -o <archivo>.json`, con la entrada estandar cerrada para que la comprobacion de actualizaciones no pida respuesta. Los correos y usuarios se validan antes (se rechazan espacios, opciones y caracteres de shell).
- Los sitios "loud", que pueden avisar al objetivo (por ejemplo con un correo de restablecimiento), se omiten automaticamente porque la entrada no es interactiva; aparecen como `Skipped`.
- Guarda `results/user_scanner/<objetivo>_<modo>_<fecha>.txt` (salida + resumen), y el `.json` original; el reporte `.pdf` se guarda en `cazador-resultados/`. El PDF muestra conteos, primero los encontrados con sus datos y enlaces, luego errores/limites/omitidos con el motivo, y al final los no encontrados en columnas. Si el JSON falta, se analiza la salida de pantalla.
- Muestra `[+] PDF guardado en: ...` y lo abre con las mismas reglas que Sherlock/Holehe (`--no-open`, `CAZADOR_NO_OPEN`, solo terminal interactiva).
- Limitaciones: user-scanner 1.5.2.7 requiere `httpx<0.29`, por lo que pip puede bajar `httpx` 0.29 a 0.28.1 (en las pruebas `pip check` no reporto conflictos). Muchos sitios responden 403 o bloquean sin proxies y quedan como error (resultado desconocido). Un "encontrado" no garantiza que la cuenta sea de la misma persona; en modo correo algunos sitios pueden dar falsos positivos.

## Ignorant (opcion 11, `--ignorant`)

[ignorant](https://github.com/megadose/ignorant) revisa si un telefono esta usado en **Amazon, Instagram y Snapchat**.

- Acepta el numero con o sin `+` (se agrega solo, igual que en Info de Telefono). Con `phonenumbers` se separa en codigo de pais y numero nacional, y se llama `ignorant --no-color --no-clear <codigo> <nacional>` con solo digitos (con `+1` ignorant mostraria `++1` y Snapchat no reconoceria el codigo).
- Guarda `results/ignorant/<digitos>_<fecha>.txt` y el reporte `.pdf` en `cazador-resultados/` con el estado de cada sitio: Encontrado `[+]`, No usado `[-]`, Limite o error `[x]`.
- Limitaciones: Instagram y Snapchat suelen limitar las consultas sin proxies; `[x]` significa resultado desconocido. ignorant 1.2 comprueba su version en PyPI al iniciar y, si hay una nueva, intenta actualizarse solo con pip. Solo revisa 3 sitios.

## Pivote Correo -> Usuario (opcion 12, `--pivot`)

No necesita instalar nada (solo biblioteca estandar).

- Valida el correo y genera usuarios candidatos desde la parte local: la parte local sin el alias `+etiqueta`, sin separadores (`john.doe` -> `johndoe`, `john_doe`) y sin digitos finales (`maria.lopez1993` -> `maria.lopez`, `marialopez`). Se eliminan duplicados, se descartan los de menos de 3 caracteres y se muestran como maximo 8.
- Consulta el perfil **publico** de Gravatar (`https://en.gravatar.com/<sha256>.json`, hash SHA-256 del correo en minusculas). Si existe, muestra nombre, usuario preferido, perfil, descripcion, foto (solo la URL) y cuentas enlazadas; el usuario preferido y los usuarios de esas cuentas se agregan a los candidatos. Un 404 (sin perfil publico) o un error de red se informan sin fallar. Gravatar puede devolver un perfil generado con nombre tipo `g2-<hash>`; ese nombre se muestra pero no se usa como candidato.
- Genera enlaces directos a Instagram, Facebook, TikTok, X, GitHub y Telegram para cada candidato y guarda `results/pivot/<email>_<fecha>.txt` y el `.pdf` en `cazador-resultados/` (enlaces clicables, apertura automatica con las mismas reglas).
- En el menu, al terminar ofrece buscar un candidato con Sherlock, Maigret o User Scanner (usuario); Enter omite. Con `--pivot` no pregunta.
- Los candidatos son hipotesis: verifica cada perfil antes de atribuirlo a una persona.

## Imagen de Perfil + Busqueda Inversa (opcion 13, `--image`)

No necesita instalar nada (solo biblioteca estandar: `urllib`, `hashlib`, `json`, `ipaddress`, `socket`).

- **Fuentes:** foto publica de Telegram (`og:image` de `t.me/<usuario>`; si solo hay el logo generico se informa), avatar de Gravatar (`https://www.gravatar.com/avatar/<sha256>?s=512&d=404`; un 404 se informa sin fallar), avatar de GitHub (`https://api.github.com/users/<usuario>` -> `avatar_url`), una URL directa de imagen `http(s)` o un **archivo local** (por ejemplo una foto guardada a mano desde WhatsApp; el original no se modifica).
- **Deteccion automatica (`--image-type auto`):** archivo existente -> `file`; URL `t.me` -> `telegram`; URL de perfil `github.com/<usuario>` -> `github`; otra URL -> `url`; correo -> `gravatar`; `@usuario` -> `telegram`; un usuario sin prefijo se toma como Telegram (usa `--image-type github` o el prefijo `github:` / `tg:`). Prefijos aceptados: `github:`, `gh:`, `tg:`, `telegram:`, `gravatar:`, `file:`, `url:`. En el menu se elige el tipo: 1 Telegram, 2 Gravatar (email), 3 GitHub, 4 URL directa, 5 Archivo local (Enter = automatico).
- **Seguridad:** solo `http`/`https` (se rechaza `file://` y otros esquemas), se bloquean `localhost`, IPs loopback, privadas, link-local y reservadas, tambien tras resolver el DNS y en cada redireccion; limite de 10 MB; se comprueba que el contenido sea JPEG, PNG, GIF o WebP por sus bytes magicos; nombres de archivo saneados.
- **Guardado:** `results/images/telegram_<usuario>_<fecha>.<ext>`, `gravatar_<hash12>_<fecha>.<ext>`, `github_<usuario>_<fecha>.<ext>`, `url_<hash12>_<fecha>.<ext>`, junto con el reporte `<nombre>_<fecha>.txt`; el `.pdf` se guarda en `cazador-resultados/`. Se registran tipo y etiqueta de fuente, URL publica, ruta, tamano, formato, dimensiones y SHA-256.
- **Busqueda inversa:** si hay URL publica se generan enlaces por URL para Google Lens, Yandex Images, Bing Visual Search y TinEye; siempre se incluyen los enlaces de subida manual (utiles para archivos locales). El PDF tiene todos los enlaces clicables y se abre solo con las mismas reglas que Sherlock (`--no-open`, `CAZADOR_NO_OPEN`, solo si la salida es terminal).
- **SerpApi (opcional):** si defines `SERPAPI_API_KEY`, se consulta Google Lens via SerpApi: con URL publica `GET https://serpapi.com/search.json?engine=google_lens&url=...`; con archivo local se sube primero con `POST https://serpapi.com/image` (multipart, campo `image` y `api_key` como campo del formulario; maximo 500 KB; JPG, PNG o WebP) y luego se busca con `image_id`. Se muestran hasta 25 coincidencias exactas y visuales. Sin clave se omite con un aviso. La clave nunca se imprime ni se guarda en los reportes (se redacta de cualquier error).
- **Limites:** ningun buscador gratuito garantiza un porcentaje fijo de acierto. Google Lens evita identificar por rostro a personas particulares; Yandex suele ser el mas fuerte para rostros y escenas; TinEye encuentra copias exactas y la aparicion mas antigua. PimEyes y FaceCheck.ID son servicios de pago solo web. WhatsApp no expone fotos de perfil publicamente sin sesion.

```bash
export SERPAPI_API_KEY=tu_clave   # opcional
python cazadorrecon.py --image @telegram --no-open
python cazadorrecon.py --image user@example.com --image-type gravatar --no-open
```


## WHOIS / Reconocimiento de Dominio (opcion 14, `--whois`)

- Acepta un dominio o una URL (`example.com`, `https://Example.com/ruta`): quita esquema, ruta, puerto y punto final, pasa a minusculas y convierte dominios internacionales (IDN) a punycode. Rechaza entradas vacias, que empiezan por `-`, con espacios o caracteres de shell, correos e IPs.
- Usa el binario `whois` si esta instalado. Si falta, se instala solo (`pkg install whois` en Termux, `sudo apt install whois` en Debian/Kali), salvo con `--no-auto-install`.
- Si `whois` no esta disponible o falla (por ejemplo si la red bloquea el puerto 43), consulta **RDAP por HTTPS** con la biblioteca estandar (`https://rdap.org/domain/<dominio>`, solo redirecciones HTTPS, tiempo y tamano limitados) y guarda tambien el JSON.
- Muestra las IPs resueltas por DNS (`socket.getaddrinfo`), registrador, fechas, servidores de nombres y estado.
- Guarda `.txt` y un PDF con enlaces clicables al sitio y a RDAP en `cazador-resultados/`. El PDF se abre solo con las mismas reglas que Sherlock (`--no-open`, `CAZADOR_NO_OPEN`, solo si la salida es terminal).

## ExifTool - Metadatos de Archivos / Fotos (opcion 15, `--exif`, `--clean`)

- Lee los metadatos de un archivo local con `exiftool -j` (si falla, usa la salida de texto). La ruta se pasa siempre despues de `--`, asi que un nombre que empieza por `-` nunca se interpreta como opcion. En la linea de comandos usa `--exif=-archivo.jpg` o `--exif ./-archivo.jpg`.
- Si falta `exiftool`, se instala solo: `pkg install exiftool` (Termux) o `sudo apt install libimage-exiftool-perl` (Debian/Kali).
- Resalta los campos sensibles para la privacidad: GPS (con enlace a OpenStreetMap solo si hay latitud/longitud validas), marca y modelo de camara, software, autor, fechas, dimensiones, tipo MIME y tamano.
- Limpieza opcional: en el menu pregunta `Crear una copia SIN metadatos con mat2? ... [s/N]`; por CLI usa `--clean`. Usa `mat2` (`pkg install mat2` / `sudo apt install mat2`) y **nunca modifica ni borra el original**: mat2 crea `<nombre>.cleaned.<ext>` junto al archivo. Si esa copia ya existe, no se sobrescribe.
- Guarda `.txt` en `results/exif/` y el PDF en `cazador-resultados/`.

## theHarvester - OSINT de Dominio (opcion 16, `--harvester`, `--harvester-sources`)

- Usa el mismo validador de dominios que WHOIS.
- Busca `theHarvester` y `theharvester` (Kali instala `theharvester`; la instalacion desde GitHub crea `theHarvester`), tambien en `.venv/bin`, `bin/` y `~/.local/bin`.
- Si falta, se instala solo: `theharvester` con apt en Kali. En Debian/Termux no hay paquete, asi que se instala con pip desde GitHub en la version 4.11.1 (`pip install 'git+https://github.com/laramies/theHarvester.git@4.11.1'`), porque la rama principal actual exige Python >= 3.14 y el paquete de PyPI es un 0.0.1 vacio. Requiere `git`.
- Fuentes por defecto, rapidas y sin clave de API: `crtsh,certspotter,hackertarget,rapiddns,duckduckgo` (compatibles con theHarvester 4.x; `anubis` ya no aparece en esa version). Cambia las fuentes con `--harvester-sources` o en el menu.
- Se ejecuta sin shell, con tiempo limite de 300 s. Lee el JSON/XML que genera theHarvester y su salida de texto: emails, hosts/subdominios, IPs, ASNs y URLs.
- Guarda `.txt`, `.json`/`.xml` y un PDF con conteos y hosts clicables en `cazador-resultados/`. theHarvester recorta el nombre en el ultimo punto, por eso los archivos usan `example_com_<fecha>`.

## IP Geolocation / Recon (opcion 17, `--ip`)

- Acepta una IPv4, una IPv6 (tambien entre corchetes) o un dominio, que se resuelve primero por DNS. Rechaza entradas vacias, que empiezan por `-`, con espacios o caracteres de shell.
- Las IPs privadas, loopback, link-local, multicast, no especificadas o reservadas se informan localmente y **no se envian** a ningun servicio externo.
- Para IPs publicas consulta por HTTPS `https://ipwho.is/<ip>` y, si falla, `https://ipinfo.io/<ip>/json` (sin clave de API), y hace DNS inverso.
- Muestra pais, region, ciudad, codigo postal, zona horaria, ISP, organizacion, ASN, DNS inverso y coordenadas aproximadas con enlace a OpenStreetMap solo si son validas.
- Incluye siempre el aviso de que la geolocalizacion por IP es **aproximada** (nivel de proveedor/ciudad, no una direccion exacta) y puede reflejar una VPN o el NAT del operador.
- Guarda `.txt` y `.json` en `results/ip/` y el PDF en `cazador-resultados/`.


## Carpeta de PDFs y pregunta "Quieres PDF?"

- **Todos los PDF** de las 17 herramientas se guardan juntos en una sola carpeta `cazador-resultados/`. En Android (Kali NetHunter / Termux) es `/sdcard/Download/cazador-resultados/`; si `/sdcard/Download` no existe, se usa `~/storage/downloads/cazador-resultados/` (Termux con `termux-setup-storage`); si ninguna esta disponible o no se puede escribir, se usa `cazador-resultados/` dentro de la carpeta de CazadorRecon y se avisa una vez. `CAZADOR_PDF_DIR` permite elegir otra carpeta, y si defines `CAZADOR_RESULTS_DIR` los PDF quedan junto a esa carpeta (util para pruebas). Los nombres llevan la herramienta, el objetivo y la fecha, por ejemplo `sherlock_<username>_<fecha>.pdf`, `holehe_<email>_<fecha>.pdf`, `user-scanner_<objetivo>_<fecha>.pdf`, `pivot_<email>_<fecha>.pdf`, `images_<fuente>_<fecha>.pdf`, `whois_<dominio>_<fecha>.pdf`, `exif_<archivo>_<fecha>.pdf`, `harvester_<dominio>_<fecha>.pdf` e `ip_<ip>_<fecha>.pdf`. Si ya existe un archivo con el mismo nombre se agrega `_2`, `_3`, etc.
- Los demas archivos (`.txt`, `.json`, `.xml`, imagenes descargadas) siguen en `results/<herramienta>/`.
- Al abrir cualquier opcion del menu, o al usar una opcion por CLI en una terminal, CazadorRecon pregunta `Quieres generar PDF de los resultados? (yes/no):`. Respuestas validas: `yes`, `y`, `si`, `sí`, `s` / `no`, `n`.
  - **yes:** al terminar crea el PDF en `cazador-resultados/` y lo abre solo con las reglas de siempre (`--no-open`, `CAZADOR_NO_OPEN`, solo si la salida es terminal).
  - **no:** no crea ningun PDF y muestra los resultados completos en pantalla (y los guarda en `.txt` como siempre).
- Sin terminal (scripts, tuberias) no pregunta y genera el PDF como antes, salvo que uses `--no-pdf`.
- `--pdf` genera el PDF sin preguntar; `--no-pdf` no genera PDF ni pregunta. No se pueden usar juntos.
- Herramientas que antes no tenian PDF (Maigret, WhatsApp, Telegram, TikTok, Web Downloader/HTTrack, Info de Telefono y PhoneInfoga) ahora tambien preguntan y, si respondes yes, crean un PDF con sus resultados en `cazador-resultados/`.

## Otras herramientas recomendadas


### theHarvester
```bash
pip install theHarvester
```

### Ignorant

Ya integrado como opcion 11 (se instala solo si falta).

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
