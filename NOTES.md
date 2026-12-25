# Notas del proyecto - CazadorRecon v21.0

Documento de mantenimiento de `cazadorrecon.py`.

## Cambios en esta actualizacion (rama `fix/v21-bugs-tests-notes`)

### Seguridad
- **Info de Telefono (opcion 8):** antes se ejecutaba `python -c '...phonenumbers.parse("{phone}")...'` mediante shell con la entrada sin escapar, lo que permitia inyeccion de comandos y fallaba si `python` no estaba en el PATH. Ahora se usa la libreria `phonenumbers` directamente en Python.
- **Sherlock, Maigret, HTTrack:** antes usaban `os.system` / `subprocess.run(..., shell=True)` con interpolacion de texto. Ahora se ejecutan con `subprocess.run([binario, ...args], check=False)` sin shell, pasando cada dato como argumento literal.
- Los nombres de archivo y carpetas generados a partir de la entrada del usuario se sanitizan (sin `/`, `..` ni caracteres especiales), evitando escribir fuera de `results/`.

### Correcciones
- Numeros de telefono invalidos ya no muestran un traceback de `NumberParseException`; se muestra un mensaje claro en espanol pidiendo formato internacional.
- Si una herramienta externa no esta instalada, se detecta con `shutil.which` (y como respaldo junto al interprete, util con `.venv`) y se indica como instalarla. Ya no se simula exito.
- Se revisa el codigo de salida (`returncode`): solo se imprime `[OK]` si el comando termino con 0. HTTrack ya no reporta `[OK]` cuando falla.
- `argparse` estaba importado pero nunca se usaba (`--help` y `--menu` se ignoraban). Ahora hay flags reales: `--menu`, `--version`, `--phone NUMERO` y `--help`. Sin flags se abre el menu.
- El menu ya no lanza `EOFError` con la entrada cerrada; `EOFError` y `KeyboardInterrupt` (Ctrl+C) terminan con codigo 0.
- Ya no se crean carpetas `results/` al importar o iniciar; se crean bajo demanda al guardar resultados.
- El wrapper `codecs.getwriter("utf-8")(sys.stdout.buffer)` se reemplazo por `reconfigure(encoding="utf-8")`, mas seguro.
- Los helpers de proxies/Tor se conservan, pero `proxies.txt` se busca junto al script y si no existe se devuelve una lista vacia. `requests` se importa solo si se usan.
- README decia v20.4; ahora coincide con v21.0.

### Nuevas funciones
- **Holehe** (OSINT de email) agregado como opcion 3 del menu, como ya listaba el README. Se ejecuta con `--no-clear --no-color` dentro de `results/holehe/`; la salida se captura, se muestra y se guarda en `results/holehe/<email>_<fecha>.txt`. No se usa `-C` porque holehe 1.61 termina con `exit("All results...")` y devuelve codigo 1 aunque haya funcionado, lo que se confundiria con un error.
- Resultados de Info de Telefono guardados en `results/phone/` (ubicacion, operador, zona horaria, pais/region, tipo de linea, validez).
- TikTok guarda una nota con la URL del perfil en `results/tiktok/`.
- WhatsApp y Telegram mostraban `[!] En desarrollo / pendiente` (implementados despues, ver abajo).
- Opcion invalida en el menu muestra un aviso.

### Archivos agregados
- `requirements.txt`: `requests`, `phonenumbers`, `holehe`.
- `.gitignore`: `.venv/`, `__pycache__/`, `*.pyc`, `results/`, `.pytest_cache/`, `proxies.txt`, etc.
- `tests/test_cazadorrecon.py`: suite con `unittest` + `unittest.mock`.
- `NOTES.md`: este documento.

## Instalacion automatica bajo demanda (actualizacion posterior)

Agregada despues de que el usuario probo la version anterior y noto que habia que instalar cada herramienta a mano.

- **Busqueda de ejecutables (`find_tool`):** busca en el PATH, junto al interprete actual (`Path(sys.executable).parent`, y `Scripts/` en Windows) y en `./.venv/bin` del proyecto. Asi encuentra `sherlock`, `maigret` y `holehe` instalados en `.venv/bin` aunque se ejecute `.venv/bin/python cazadorrecon.py` sin activar el entorno. `find_binary` se mantiene como alias.
- **`ensure_tool`:** si falta `sherlock`, `maigret`, `holehe` o `httrack` al elegir la opcion, muestra `[*] Instalando dependencias para '<tool>'...`, instala sin shell con `subprocess.run([...], check=False)` y vuelve a comprobar con `find_tool`. Si aparece, muestra `[OK] '<tool>' instalado correctamente.` y ejecuta la opcion.
  - sherlock -> `pip install sherlock-project`; maigret -> `pip install maigret`; holehe -> `pip install holehe` (con el pip del entorno adecuado, ver abajo).
  - httrack -> Termux `pkg install -y httrack`; Debian/Ubuntu `apt-get install -y httrack` (root) o `sudo -n apt-get install -y httrack`; macOS `brew install httrack`. `sudo -n` evita quedarse esperando una contrasena.
- **`ensure_python_package`:** Info de Telefono instala `phonenumbers` con pip si falla el import y reintenta una vez.
- **Fallos:** si la instalacion falla o el ejecutable sigue sin aparecer, se muestra `[!] No se pudo instalar ...` con el comando manual y se vuelve al menu. Nunca se imprime `[OK]` en ese caso. Una instalacion fallida no se reintenta en la misma ejecucion.
- **Uso sin `pip install` previo:** `cazadorrecon.py` solo importa modulos de la biblioteca estandar en el nivel superior; `requests` y `phonenumbers` se importan de forma diferida. Asi `git clone ... && python cazadorrecon.py` abre el menu aunque no haya ningun paquete instalado.
- **Entorno para pip (`get_pip_python`):** si el Python actual tiene pip y no es un Python de sistema "externally managed" (PEP 668), instala ahi. Si no (p. ej. Debian/Ubuntu con `python3` sin pip), crea `./.venv` junto al script con `python -m venv` e instala ahi; `add_project_venv_to_path` agrega su `site-packages` para poder importar `phonenumbers`, y `find_tool` busca los ejecutables en `./.venv/bin`. Se comprobo en una copia limpia con el `python3` del sistema (sin pip): se creo `.venv` y se instalaron phonenumbers, sherlock, maigret y holehe automaticamente.
- **`--no-auto-install`:** desactiva la instalacion automatica y solo muestra las instrucciones manuales.
- Se mantienen las garantias anteriores: sin `shell=True`, sin inyeccion de comandos, salida limpia con EOF/Ctrl-C, `[OK]` solo con codigo 0, resultados en `results/...` y el manejo especial de holehe (sin `-C`).

## PhoneInfoga (actualizacion posterior)

Pedido del usuario: "Puedes agregar phoneinfoga".

- **Version verificada:** PhoneInfoga v2.11.0 (ultima release en GitHub, publicada el 2024-02-21). Es un binario de Go; las instrucciones antiguas del README (`pip install -r requirements.txt`) eran de la v1 y se eliminaron.
- **Assets:** `phoneinfoga_<OS>_<arch>.tar.gz` con OS = Linux, Darwin, Windows y arch = x86_64, arm64, armv7, armv6, i386 (Darwin solo x86_64 y arm64), mas `phoneinfoga_checksums.txt` (SHA256).
- **Menu:** PhoneInfoga es la opcion 9 y Salir pasa a 10. Nuevo flag `--phoneinfoga NUMERO`.
- **Busqueda:** `find_tool` tambien revisa `bin/` junto al script (`bin/` agregado a `.gitignore`).
- **Auto-instalacion (`install_phoneinfoga`):** usa solo la biblioteca estandar (`urllib.request`, `tarfile`, `platform`, `hashlib`). Elige el asset segun `platform.system()` y `platform.machine()`, descarga el `.tar.gz` y el archivo de checksums, verifica SHA256, extrae solo el archivo `phoneinfoga` (se ignoran rutas y `..`) a `bin/phoneinfoga` con permisos 0o755 y comprueba que `phoneinfoga version` funcione. Respeta `--no-auto-install`. Arquitectura no soportada, fallo de red, checksum incorrecto o binario que no ejecuta: mensaje claro con instrucciones manuales, sin `[OK]`.
- **Ejecucion (`run_phoneinfoga`):** valida el numero (`normalize_phone_arg`): rechaza valores que empiezan con `-`, caracteres raros o de shell, y longitudes fuera de 5-15 digitos; normaliza a `+` y digitos. Ejecuta `[binario, "scan", "-n", numero]` sin shell, muestra la salida y, solo si el codigo es 0, la guarda en `results/phoneinfoga/<numero>_<fecha>.txt` y muestra `[OK]`.
- **Binario:** el de Linux x86_64 es `statically linked` (`file`), `ldd` dice "not a dynamic executable".
- **Scanners:** sin claves funcionan `local`, `googlesearch` (solo genera enlaces) y `ovh` (rangos limitados). `numverify` necesita `NUMVERIFY_API_KEY`; `googlecse` necesita `GOOGLECSE_CX` y `GOOGLE_API_KEY`.
- **Termux:** al ser estatico no depende de glibc, pero no se probo en Android. Si no ejecuta, se sugiere `pkg install golang && go install github.com/sundowndev/phoneinfoga/v2@latest`.
- Prueba real en esta maquina: se instalo en `bin/phoneinfoga` (PhoneInfoga 2.11.0-5f6156f) y `--phoneinfoga +12025550123` termino con "2 scanner(s) succeeded" y guardo el resultado.

## Cambio de numeracion del menu

| Antes | Ahora |
|---|---|
| 1 Sherlock | 1 Sherlock |
| 2 Maigret | 2 Maigret |
| - | 3 Holehe (nuevo) |
| 3 WhatsApp | 4 WhatsApp |
| 4 Telegram | 5 Telegram |
| 5 TikTok | 6 TikTok |
| 6 HTTrack | 7 HTTrack |
| 7 Info de Telefono | 8 Info de Telefono |
| 8 Salir | 10 Salir |
| - | 9 PhoneInfoga (nuevo, posterior) |

## Limitaciones conocidas
- WhatsApp OSINT y Telegram OSINT siguen siendo marcadores de posicion (pendientes).
- Sherlock, Maigret, Holehe y HTTrack son programas externos: ahora se instalan solos bajo demanda, pero la instalacion necesita internet y, para HTTrack en Linux, permisos de administrador (root o sudo sin contrasena). En Termux, `pkg` no requiere root.
- La instalacion automatica de HTTrack no se probo en Termux ni macOS.
- Crear `./.venv` requiere el modulo `venv` (`python3.X-venv` en Debian/Ubuntu/Kali). Si falta, hay respaldos con `virtualenv` o `pip install --user` (ver seccion de Kali NetHunter). No se probo en un Termux real.
- TikTok solo genera la URL del perfil; no consulta datos del perfil.
- Info de Telefono, WhatsApp OSINT y PhoneInfoga necesitan el codigo de pais (ej. `+12025550123`). Si falta el `+` inicial (ej. `12025550123` o `1 (202) 555-0123`), se agrega solo y se muestra `[i] Sin '+': usando +12025550123`. Letras, opciones (`--help`), numeros que empiezan con `-` o caracteres de shell se siguen rechazando.
- La ubicacion y el operador provienen de los metadatos de `phonenumbers`; pueden estar vacios o desactualizados (sobre todo para moviles con portabilidad).
- Los helpers de proxies/Tor no estan conectados a ninguna opcion del menu.
- No se probo en un dispositivo Termux real; las pruebas se ejecutaron en Linux con Python 3.13.

## Como ejecutar las pruebas

```bash
python -m unittest discover -s tests -v
# o dentro del entorno virtual:
.venv/bin/python -m unittest discover -s tests -v
```

Las pruebas usan directorios temporales (`CAZADOR_RESULTS_DIR` / `mock`) para no ensuciar el repositorio, y simulan los binarios externos, por lo que no necesitan sherlock, maigret ni httrack instalados.

Comprobacion rapida manual:

```bash
python cazadorrecon.py --help
python cazadorrecon.py --version
python cazadorrecon.py --phone +12025550123
python cazadorrecon.py < /dev/null   # menu con entrada cerrada, debe salir con codigo 0
```

## Telegram OSINT, WhatsApp OSINT y animacion de inicio (actualizacion posterior)

Pedido del usuario: desarrollar las opciones de Telegram y WhatsApp y agregar una animacion estilo terminal de un cazador disparandole a un ave al abrir el programa.

### Telegram OSINT (opcion 5, `--telegram USUARIO`)
- `normalize_telegram_username` acepta `usuario`, `@usuario`, `t.me/usuario`, `https://t.me/usuario` (tambien `telegram.me` y `/s/`) y exige `^[A-Za-z0-9_]{4,32}$`. Cualquier otra cosa (espacios, `;`, rutas, otros dominios) se rechaza sin hacer ninguna peticion.
- Descarga `https://t.me/<usuario>` con `urllib.request` (User-Agent propio, timeout 12 s, limite de tamano). No necesita paquetes externos.
- Analiza el HTML con `html.parser`: `og:title`, `og:description`, `og:image`, `tgme_page_title`, `tgme_page_description`, `tgme_page_extra`, enlaces de accion y foto. `<br>` se convierte en espacio.
- Clasificacion observada en paginas reales: "N subscribers" = canal; "N members[, N online]" = grupo; "N monthly users" o boton "Start Bot" = bot; solo `@usuario` = usuario. Si no hay `tgme_page_title` y `og:title` es "Telegram: Contact @..." (o la descripcion dice "If you have Telegram, you can contact..."), se informa "No encontrado o sin perfil publico".
- Guarda `results/telegram/<usuario>_<fecha>.txt`. Errores HTTP o de red: mensaje claro, sin traceback, sin `[OK]` y sin guardar.
- Codigo de salida de `--telegram`: 0 si se obtuvo y analizo la pagina (aunque el usuario no exista), 1 si el usuario no es valido o falla la consulta.

### WhatsApp OSINT (opcion 4, `--whatsapp NUMERO`)
- Rechaza entradas que no pasan `normalize_phone_arg` (inyecciones, opciones, longitudes invalidas) y reutiliza `phone_lookup(..., save=False)`, que instala `phonenumbers` si falta y respeta `--no-auto-install`. Numeros no validos: no se generan enlaces.
- Muestra E.164, digitos internacionales, pais/region, ubicacion, operadora, tipo de linea, validez y zona horaria, mas `https://wa.me/<digitos>` y `https://api.whatsapp.com/send?phone=<digitos>`.
- Consulta opcional de `api.whatsapp.com/send?phone=<digitos>` solo para mostrar codigo HTTP y titulo; los errores de red se informan sin traceback.
- Honestidad: esa pagina responde HTTP 200 para cualquier numero, asi que el estado siempre es "NO VERIFICADO" y se imprime: "[i] Nota: WhatsApp no confirma públicamente si un número tiene cuenta sin sesión autenticada o API oficial/de terceros. Usa los enlaces de arriba para verificarlo manualmente."
- Guarda `results/whatsapp/<digitos>_<fecha>.txt`. Salida de `--whatsapp`: 0 si el numero es valido, 1 si no.

### Animacion de inicio
- `play_hunter_animation()`: 12 cuadros ASCII (solo caracteres ASCII, maximo 56 columnas) de unos 2,2 s. El ave cruza el cielo, el cazador levanta y apunta el rifle, dispara (`* BANG!`), la bala viaja, impacto (`POW!` y plumas), el ave cae y aparece el banner `CazadorRecon v21.0`.
- Redibuja con `\033[H\033[2J`. `Ctrl+C` durante la animacion la salta y abre el menu.
- Se reproduce al abrir el menu (`--menu` o sin opciones) solo si stdin y stdout son terminal (isatty) y no se paso `--no-anim`. Nunca con `--help`, `--version`, `--phone`, `--phoneinfoga`, `--telegram`, `--whatsapp` ni con salida redirigida.
- `--anim` reproduce la animacion una vez y sale. `--no-anim` y `--anim` aparecen en `--help`.
- Los imports de nivel superior siguen siendo solo de la biblioteca estandar (`time`, `textwrap`, `urllib`, `html.parser` se importan dentro de las funciones).

## Kali NetHunter: falta `ensurepip` (actualizacion posterior)

Problema visto en Kali NetHunter real (Python 3.13.9 sin `python3.13-venv`): `python -m venv .venv` fallaba con "ensurepip is not available", y el mensaje sugeria `sudo apt install python3-venv`, que en Kali Rolling intenta subir Python a 3.14 y falla por dependencias. Ademas, `python -m venv` dejaba un `./.venv` a medias. Resultado: 20 pruebas fallaban y Phone Info / WhatsApp / Sherlock / Maigret / Holehe no podian instalar `phonenumbers` ni las herramientas.

Cambios en `cazadorrecon.py`:

- **Mensaje con la version exacta:** `venv_package_name()` devuelve `python{major}.{minor}-venv` (p. ej. `python3.13-venv`). Si no hay forma de instalar, se muestra `sudo apt install python3.X-venv`, `o: sudo apt install python3-pip` y la opcion `virtualenv`. En Termux se indica `pkg install python`.
- **Respaldos en `get_pip_python()`** cuando `python -m venv` falla o deja un `./.venv` sin pip:
  1. `virtualenv -p <sys.executable> .venv`, si existe el comando virtualenv.
  2. Si el Python del sistema tiene pip: `pip install --user <paquete>` (con `--break-system-packages` solo si hay `EXTERNALLY-MANAGED`, PEP 668). Despues se agrega el site-packages de usuario a `sys.path` para poder importar `phonenumbers`.
  3. Si nada funciona: se borra el `./.venv` a medias (`shutil.rmtree`) y se devuelve `None`. No se reintenta en la misma ejecucion y nunca se imprime `[OK]`.
- **`find_tool()`** tambien busca en `site.USER_BASE/bin` (y Scripts en Windows) y en `~/.local/bin`, para encontrar sherlock, maigret y holehe instalados con `--user` aunque `~/.local/bin` no este en el `PATH`.
- Los imports de nivel superior siguen siendo solo de la biblioteca estandar (`site` se importa dentro de las funciones) y no se usa `shell=True`.

Cambios en las pruebas:

- Las pruebas de Phone Info, WhatsApp y auto-instalacion ya no dependen del pip/venv del equipo: usan `phonenumbers` solo si ya esta disponible (si no, se omiten con un motivo en espanol) y simulan `get_pip_python`. Asi no lanzan instalaciones reales.
- `test_network_failure` de PhoneInfoga simula que phoneinfoga no esta instalado (fallaba si el equipo ya lo tenia en `/usr/local/bin`).
- `BaseCase` reinicia `_VENV_FAILED` y `_PIP_USER_FALLBACK` entre pruebas.
- Nuevas pruebas (`TestKaliEnsurepipFallback`): nombre versionado `pythonX.Y-venv`, limpieza del `./.venv` a medias y sin reintentos, respaldo con virtualenv, respaldo `pip install --user --break-system-packages`, site-packages de usuario y busqueda en `~/.local/bin`.

## Reporte PDF de Sherlock (actualizacion posterior)

Pedido del usuario: que los resultados de Sherlock se abran en PDF al terminar.

- **PDF sin dependencias:** `write_results_pdf()` genera PDF 1.4 a mano (objetos, xref con offsets reales, trailer, `startxref`) con fuentes estandar Helvetica/Helvetica-Bold y `WinAnsiEncoding`. Tamano carta, margenes de 48 pt, encabezado con barra oscura y linea de acento en la pagina 1, encabezado compacto en las siguientes y pie `Pagina X de Y`.
- **Enlaces clicables:** cada fragmento de URL `http://`/`https://` lleva una anotacion `/Subtype /Link` con `/A << /S /URI ... >>`. Los caracteres no ASCII de la URI se codifican en UTF-8 y se escapan en octal.
- **Texto seguro:** `pdf_safe_text()` conserva Latin-1 (acentos y ñ), compone con NFC, translitera otros caracteres con NFKD y reemplaza lo imposible por `?`; `\`, `(` y `)` se escapan.
- **Lectura del `.txt`:** Sherlock 0.16 trae `--txt` desactivado por defecto, por lo que antes no existia `results/sherlock/<username>.txt`. Ahora Sherlock se ejecuta con `--txt` (Maigret no cambia). `parse_sherlock_output()` ignora la linea `Total Websites Username Detected On : N`. `find_sherlock_txt()` prueba `<username>.txt`, luego el nombre sanitizado y, como respaldo, el unico `.txt` creado durante esa ejecucion.
- **Apertura:** `open_file_default()` prueba `termux-open`, `xdg-open` (solo con `DISPLAY`/`WAYLAND_DISPLAY`), `open` en macOS y `os.startfile` en Windows; usa `subprocess.Popen([...])` sin shell, con salida a `DEVNULL` y `start_new_session=True`, y captura `OSError`. Sin visor muestra la ruta y un consejo para Android/NetHunter. Solo se intenta si stdout es una terminal, sin `--no-open` y sin `CAZADOR_NO_OPEN`.
- Si Sherlock falla (`rc != 0`) no se genera PDF. Si falta el `.txt` o falla la escritura se avisa sin traceback.
- Pruebas nuevas: `TestSherlockPdf` y `TestOpenPdf` (estructura y offsets xref, enlaces, varias paginas, vacio, caracteres especiales, exito/fallo de Sherlock, orden de abridores, TTY, `--no-open`, `CAZADOR_NO_OPEN`, `OSError`; verificacion con `pdfinfo`/`pdftotext` si estan instalados).

## Reporte PDF de Holehe (actualizacion posterior)

Pedido del usuario: que Holehe (opcion 3) genere y abra un PDF al terminar, igual que Sherlock.

- **Analisis:** `parse_holehe_output()` quita codigos ANSI, normaliza `\r` (barra de progreso tqdm en stderr) y clasifica las lineas `[+]` (encontrado, con datos extra opcionales), `[-]` (no encontrado) y `[x]` (limite o error). Ignora la leyenda final `[+] Email used, [-] Email not used, [x] Rate limit`, creditos y cabecera, y lee `N websites checked` como total revisado.
- **PDF:** `write_holehe_pdf()` reutiliza `_PdfDoc`, `pdf_safe_text` y `_wrap_text` sin cambiar `write_results_pdf()` de Sherlock. Encontrados primero, luego `[x]`, luego `[-]` en columnas (orden por columnas). Solo los nombres que pasan `is_domain_name()` se enlazan como `https://<dominio>`.
- **Integracion:** `holehe_lookup(email, open_pdf=True)` guarda el `.txt` igual que antes y llama a `export_holehe_pdf()`, que escribe `<mismo_nombre>.pdf`, imprime `[+] PDF guardado en: ...` y abre con `open_file_default()` si `_auto_open_allowed()` lo permite. Cualquier error del PDF se avisa con `[!]` sin perder el `.txt`.
- Pruebas nuevas: `TestHolehePdf` (analisis con ANSI, 0 encontrados, casos limite, dominios validos, estructura/enlaces del PDF, `.txt` + `.pdf`, fallo de Holehe, fallo del PDF, TTY, `--no-open`, `open_pdf=False`, menu opcion 3).

## Roadmap sugerido
1. (Hecho) WhatsApp OSINT y Telegram OSINT implementados.
2. Agregar flags CLI directos para las demas herramientas (`--sherlock`, `--maigret`, `--holehe`, `--tiktok`) para uso sin menu.
3. Permitir un pais por defecto (ej. `--region MX`) para numeros sin `+`.
4. Exportar resultados en JSON ademas de texto.
5. Integrar otras herramientas del README (SocialScan) como opciones opcionales. (PhoneInfoga, Ignorant y user-scanner ya estan integrados.)
6. Agregar integracion continua (GitHub Actions) que ejecute la suite de pruebas.
7. Opcion para usar proxies/Tor, o eliminar esos helpers si no se van a usar.

## User Scanner, Ignorant y Pivote correo -> usuario (actualizacion posterior)

Pedido del usuario: reforzar la busqueda en redes grandes (Instagram, Facebook, TikTok, X) por correo y telefono, porque Holehe no muestra resultados ahi.

- **Menu:** se agregaron 10 User Scanner (Email / Usuario), 11 Ignorant (Telefono en IG/Snap/Amazon) y 12 Pivote Correo -> Usuario (+ Gravatar); Salir pasa a 13. Las opciones 1-9 no cambian.
- **CLI:** `--user-scanner-email EMAIL`, `--user-scanner-user USUARIO`, `--ignorant NUMERO`, `--pivot EMAIL`.
- **user-scanner 1.5.2.7** (probado en Python 3.13.5): ejecutable `user-scanner`; `-e`/`-u`; sin `--only-found`, se usa `--all -v -f json -o`. Estados JSON: `Found`/`Registered`, `Not Found`/`Not Registered`, `Error`, `Skipped`. Correo invalido: codigo 1. `config.json` trae `auto_update_status: true` y, si hay version nueva, pregunta "Do you want to update?"; por eso se ejecuta con `stdin=DEVNULL`. Los modulos "loud" se omiten solos si stdin no es terminal. Dependencia `httpx[http2]>=0.27,<0.29`: al instalarlo en .venv, httpx bajo de 0.29.0 a 0.28.1 (`pip check`: sin conflictos).
- **ignorant 1.2**: argumentos posicionales `<country code> <phone number>`, ambos `nargs='+'`. Snapchat busca el codigo en un diccionario con claves de solo digitos, asi que se pasan digitos sin `+`. Salida: `[+]`, `[-]`, `[x]`, leyenda y "N websites checked"; progreso tqdm en stderr; codigo 0. `check_update()` se ejecuta antes de leer argumentos y puede auto-actualizarse con `pip3 install --upgrade ignorant`.
- **Pivote**: SHA-256 y MD5 funcionan en `https://en.gravatar.com/<hash>.json`; 404 devuelve `"User not found"`.
- Archivos nuevos en `results/user_scanner/`, `results/ignorant/`, `results/pivot/` (ignorados por git).
- Pruebas nuevas: `TestInputValidationNew`, `TestUserScanner`, `TestIgnorant`, `TestEmailPivot`, `TestNewMenuNumbering`; se actualizaron las pruebas que salian con la opcion 10.

## Imagen de Perfil + Busqueda Inversa (actualizacion posterior)

Pedido del usuario: descargar fotos de perfil publicas y buscar imagenes similares en la web.

- **Menu:** se agrego 13 Imagen de Perfil + Busqueda Inversa; Salir pasa a 14. Las opciones 1-12 no cambian.
- **CLI:** `--image FUENTE` y `--image-type {auto,telegram,gravatar,github,url,file}` (por defecto `auto`).
- **SerpApi Image API** (verificado en https://serpapi.com/image-api): `POST https://serpapi.com/image` con `multipart/form-data`; el campo del archivo se llama **`image`** (no `file`) y `api_key` se envia como campo del formulario (`-F "image=@..." -F "api_key=..."`). Tipos aceptados: JPG/JPEG, PNG, WebP. Tamano maximo **500 KB**. La respuesta JSON trae `image_id`, que caduca a los 10 minutos. Segun https://serpapi.com/google-lens-api, `image_id` sustituye a `url` en `engine=google_lens`.
- **SSRF:** se validan esquema, credenciales en la URL, IPs literales y resolucion DNS, y cada redireccion. Excepcion: `198.18.0.0/15` (RFC 2544) no se bloquea porque algunos proxies/DNS de salida ("fake-ip") lo usan para representar hosts publicos.
- **Gravatar 404:** se informa sin fallar, se guardan `.txt` y `.pdf` con los enlaces de subida manual (sin el correo, solo el hash parcial) y el codigo de salida es 1.
- Archivos nuevos en `results/images/` (ignorado por git).
- Pruebas nuevas: `TestImageHelpers`, `TestImageDownloads`, `TestSerpApiImage`, `TestImageMenuCli` (red simulada, clave ficticia `fake-serpapi-key`); se actualizaron las pruebas que salian con la opcion 13.

## WHOIS, ExifTool, theHarvester e IP Geolocation (actualizacion posterior)

Pedido del usuario: agregar WHOIS, ExifTool, theHarvester y geolocalizacion de IP.

- **Menu:** se agregaron 14 WHOIS / Reconocimiento de Dominio, 15 ExifTool (Metadatos de Archivos / Fotos), 16 theHarvester (OSINT de Dominio) y 17 IP Geolocation / Recon; Salir pasa a 18. Las opciones 1-13 no cambian.
- **CLI:** `--whois DOMINIO`, `--exif ARCHIVO`, `--clean` (solo con `--exif`), `--harvester DOMINIO`, `--harvester-sources FUENTES` (solo con `--harvester`) y `--ip IP_O_DOMINIO`.
- **Instalacion bajo demanda:** `ensure_system_tool()` usa pkg/apt/brew como HTTrack y respeta `--no-auto-install`. Paquetes: `whois`; `exiftool` (Termux) / `libimage-exiftool-perl` (Debian/Kali); `mat2`; `theharvester` (Kali).
- **theHarvester:** no esta en los repositorios de Debian ni, normalmente, en Termux. PyPI solo tiene un `0.0.1` vacio y la rama `main` actual exige Python >= 3.14, asi que el respaldo instala la etiqueta 4.11.1 desde GitHub (Python >= 3.12). Fuentes por defecto: `crtsh,certspotter,hackertarget,rapiddns,duckduckgo`; `anubis` ya no esta en la lista de fuentes de 4.11.1. theHarvester crea `~/.theHarvester/proxies.yaml` la primera vez y recorta el nombre de `-f` en el ultimo punto, por eso los archivos usan guiones bajos.
- **WHOIS sin binario o con puerto 43 bloqueado:** respaldo RDAP por HTTPS (`rdap.org`), solo biblioteca estandar, redirecciones solo HTTPS.
- **ExifTool / mat2:** `--` antes de la ruta; `--clean` nunca usa `mat2 --inplace` ni toca el original; no sobrescribe una copia `.cleaned` existente.
- **IP:** las IPs no publicas (incluidas `198.18.0.0/15`, que Python considera privadas) no se envian a ipwho.is ni a ipinfo.io. En esta maquina de pruebas el DNS devolvio `198.18.x.x` (fake-ip), por eso `--ip example.com` se trato como privada.
- **NetHunter rootless:** `whois`, `exiftool` y `mat2` se instalan con `pkg` dentro de Termux o con `apt` dentro de Kali; RDAP funciona aunque el puerto 43 este bloqueado.
- Archivos nuevos en `results/whois/`, `results/exif/`, `results/harvester/` y `results/ip/` (ignorados por git).
- Pruebas nuevas: `TestDomainValidationFour`, `TestWhoisModule`, `TestExifModule`, `TestHarvesterModule`, `TestIpModule`, `TestFourModulesCliMenu`; se actualizaron las pruebas que salian con la opcion 14.

## PDFs en cazador-resultados/ y pregunta "Quieres PDF?" (correccion posterior)

Pedido del usuario: todos los PDF en una carpeta `cazador-resultados`, y que cada herramienta pregunte si se quiere PDF.

- **Carpeta unica:** `pdf_results_dir()` devuelve `<carpeta de RESULT_DIR>/../cazador-resultados` (junto a `results/`, respeta `CAZADOR_RESULTS_DIR`) y `pdf_output_path(herramienta, nombre)` crea nombres `<herramienta>_<nombre>_<fecha>.pdf` sin colisiones. Las 11 escrituras de PDF (Sherlock, Holehe, User Scanner, Ignorant, Pivote, Imagen x2, WHOIS, ExifTool, theHarvester, IP) pasan por ahi. Si el nombre ya trae fecha, se quita para no repetirla.
- **Pregunta:** `ask_want_pdf(want_pdf=None)` pregunta solo si `sys.stdin` es una terminal y no se paso `--pdf`/`--no-pdf`. Sin terminal mantiene el comportamiento anterior (genera PDF) para no romper scripts ni pruebas. EOF o Ctrl+C en la pregunta = no.
- **Sin PDF propio antes:** Maigret, WhatsApp, Telegram, TikTok, HTTrack, Info de Telefono y PhoneInfoga usan `finish_text_report()` + `write_text_pdf()` (PDF 1.4 de texto, sin dependencias).
- **Maigret:** ahora se captura su salida para incluirla en el PDF y se imprime en pantalla igual que antes.
- `.gitignore` incluye `cazador-resultados/`.
- Pruebas nuevas: `TestPdfCentralFolder`, `TestAskWantPdf`, `TestWantPdfPerTool`.

## Veriphone (opcional) y enlace a Spy Dialer (actualizacion posterior)

Pedido del usuario: en Info de Telefono y PhoneInfoga faltaban operador, estado/ciudad y tipo de linea, y queria algo facil y rapido como Spy Dialer.

- **Veriphone v3:** `veriphone_lookup()` consulta `GET https://api.veriphone.io/v3/verify?phone=<E.164 codificado>` con `urllib` (sin dependencias) y la clave de `VERIPHONE_API_KEY` solo en `Authorization: Bearer`. Consulta estandar (1 credito), sin `mode=current` (de pago en el plan gratis). Sin clave: se omite con el consejo `export VERIPHONE_API_KEY="tu_clave"`. Errores 400/401/402/403/429/5xx, tiempo de espera, red, JSON invalido y `phone_valid: false` se manejan sin romper la herramienta; la clave se redacta de los mensajes.
- **Spy Dialer:** `format_spydialer_section()` muestra `https://www.spydialer.com/` y el numero `XXX-XXX-XXXX` solo para `+1` + 10 digitos. No hay scraping. El enlace va solo en su linea para que `write_text_pdf()` lo convierta en enlace clicable.
- **Integracion:** `phone_extra_sections()` se agrega en `phone_lookup()` solo cuando `save=True` (asi WhatsApp OSINT, que usa `save=False`, no cambia ni gasta creditos) y en `run_phoneinfoga()` despues de la salida de PhoneInfoga, solo si termino bien. Se incluye en pantalla, `.txt` y PDF.
- Pruebas nuevas: `TestVeriphoneLookup`, `TestSpyDialerLink`, `TestPhoneExtrasIntegration` (simuladas, sin red).

## Clave de Veriphone pedida una sola vez (actualizacion posterior)

Pedido del usuario: que la clave de Veriphone se pida una sola vez antes de usar la app, y que no se suba a GitHub.

- **Donde se guarda:** `cazador_config_dir()` usa `$CAZADOR_CONFIG_DIR` (para pruebas), si no `$XDG_CONFIG_HOME/cazadorrecon`, si no `~/.config/cazadorrecon`. Archivo `config.json` con `{"veriphone_api_key": "...", "veriphone_prompted": true}`. Carpeta `0700`, archivo `0600` (chmod de mejor esfuerzo), escritura atomica con temporal + `os.replace`. `.gitignore` ahora incluye `config.json` por si acaso.
- **Prioridad:** `get_veriphone_api_key()` usa `VERIPHONE_API_KEY` si no esta vacia, luego la clave guardada, luego vacio. `veriphone_lookup()` usa esta funcion y sigue enviando la clave solo en `Authorization: Bearer` y redactandola de errores.
- **Aviso unico:** `maybe_prompt_veriphone_key_once()` solo pregunta si stdin y stdout son terminal, si no hay `VERIPHONE_API_KEY` y si no se pregunto antes (`veriphone_prompted: true` o clave guardada). Lee con `getpass.getpass` (oculta). Enter vacio = omitir y guardar `veriphone_prompted: true`. Ctrl+C / EOF = cancelar sin guardar nada ni tocar una clave existente. Se llama desde `main()` antes del menu interactivo y antes de `--phone` / `--phoneinfoga`; no con `--help`, `--version` ni otras herramientas.
- **`--set-veriphone-key`:** llama con `force=True`; vuelve a preguntar aunque ya se haya preguntado. Enter vacio borra la clave guardada y deja `veriphone_prompted: true`.
- **Pruebas:** si `unittest` esta cargado y no hay `CAZADOR_CONFIG_DIR`, el aviso automatico se omite para que las pruebas existentes nunca pregunten ni toquen `~/.config` real. Pruebas nuevas: `TestVeriphoneKeyConfig`, `TestExistingTestsDoNotTouchRealConfig` (aisladas con `CAZADOR_CONFIG_DIR` temporal).

## Correcciones: clave de Veriphone en opciones 8/9 y PDFs en /sdcard/Download/cazador-resultados

Pedido del usuario: preguntar la clave al correr las opciones 8 y 9 y preguntar si guardarla; y guardar todos los PDF en `/sdcard/Download` dentro de `cazador-resultados`.

- **Clave de Veriphone:** ya no se pregunta al abrir el menu ni desde `main()`. `resolve_veriphone_key_for_run()` se llama dentro de `phone_lookup()` (solo con `save=True`, asi WhatsApp no pregunta) y en `run_phoneinfoga()` tras un escaneo correcto. Si hay `VERIPHONE_API_KEY` o clave guardada, no pregunta. Si no, y es terminal interactiva, pide la clave con `getpass`; luego pregunta `Quieres guardar esta API key para no volver a escribirla? (yes/no):`. yes: guarda en `~/.config/cazadorrecon/config.json` (0700/0600, fuera del repo). no: la clave se usa solo en memoria para esa ejecucion (se pasa como argumento, nunca a `os.environ`) y se pregunta otra vez la proxima vez. Enter / Ctrl+C / EOF: se omite esa vez y se pregunta otra vez. `veriphone_prompted` ya no bloquea la pregunta. `--set-veriphone-key` sigue sirviendo para agregar, cambiar o borrar la clave.
- **HTTP 401:** el mensaje ahora dice "Revisa tu clave de Veriphone (VERIPHONE_API_KEY o la clave guardada)".
- **PDFs:** `pdf_results_dir()` usa `$CAZADOR_PDF_DIR`; si no, `<padre de CAZADOR_RESULTS_DIR>/cazador-resultados` si esa variable esta definida; si no, `/sdcard/Download/cazador-resultados` si `/sdcard/Download` existe y se puede escribir; si no, `~/storage/downloads/cazador-resultados`; si no, `<padre de RESULT_DIR>/cazador-resultados` con un aviso `[i]` una vez. Todas las escrituras de PDF (Sherlock, Holehe, User Scanner, Ignorant, Pivote, Imagen x2, WHOIS, ExifTool, theHarvester, IP y `finish_text_report()` para Maigret, WhatsApp, Telegram, TikTok, HTTrack, Info de Telefono y PhoneInfoga) pasan por `pdf_output_path()`. Los `.txt`, `.json`, `.xml` e imagenes siguen en `results/<herramienta>/`.
- Pruebas: `TestVeriphoneKeyConfig` reescrita y nueva `TestPdfDownloadFolder` (rutas simuladas, sin tocar `/sdcard` real).

## Clave de Veriphone antes del telefono (correccion posterior)

Pedido del usuario: en las opciones 8 y 9, preguntar la API key antes de preguntar el telefono.

- Menu: la opcion 8 y la opcion 9 llaman `resolve_veriphone_key_for_run()` antes de pedir el telefono y pasan el resultado (`veriphone_api_key=...`, incluso `""` si se omitio) a `phone_lookup()` / `run_phoneinfoga()`.
- CLI `--phone` / `--phoneinfoga` y llamadas directas: si no se paso `veriphone_api_key`, se resuelve al inicio de la funcion, antes de `phonenumbers` o del binario de PhoneInfoga. El centinela `_VERIPHONE_UNSET` distingue "no resuelta" de `""` (ya preguntada y omitida), asi no se pregunta dos veces en la misma ejecucion.
- WhatsApp (opcion 4, `save=False`) sigue sin preguntar. La pregunta de PDF no cambia (al final).
- Pruebas nuevas: `TestVeriphoneKeyBeforePhone`.
