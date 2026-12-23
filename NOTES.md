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
- WhatsApp y Telegram muestran `[!] En desarrollo / pendiente`.
- Opcion invalida en el menu muestra un aviso.

### Archivos agregados
- `requirements.txt`: `requests`, `phonenumbers`, `holehe`.
- `.gitignore`: `.venv/`, `__pycache__/`, `*.pyc`, `results/`, `.pytest_cache/`, `proxies.txt`, etc.
- `tests/test_cazadorrecon.py`: suite con `unittest` + `unittest.mock`.
- `NOTES.md`: este documento.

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
| 8 Salir | 9 Salir |

## Limitaciones conocidas
- WhatsApp OSINT y Telegram OSINT siguen siendo marcadores de posicion (pendientes).
- Sherlock, Maigret, Holehe y HTTrack son programas externos: deben instalarse por separado y estar en el PATH (o en el mismo directorio que el interprete de Python).
- TikTok solo genera la URL del perfil; no consulta datos del perfil.
- Info de Telefono necesita el formato internacional con `+` y codigo de pais (ej. `+12025550123`). Sin `+` se muestra "Numero no valido".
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

## Roadmap sugerido
1. Implementar WhatsApp OSINT (por ejemplo, enlaces `wa.me` y verificacion basica) y Telegram OSINT (perfil publico `t.me/<usuario>`), guardando en `results/whatsapp/` y `results/telegram/`.
2. Agregar flags CLI directos para las demas herramientas (`--sherlock`, `--maigret`, `--holehe`, `--tiktok`) para uso sin menu.
3. Permitir un pais por defecto (ej. `--region MX`) para numeros sin `+`.
4. Exportar resultados en JSON ademas de texto.
5. Integrar otras herramientas del README (PhoneInfoga, Ignorant, SocialScan) como opciones opcionales.
6. Agregar integracion continua (GitHub Actions) que ejecute la suite de pruebas.
7. Opcion para usar proxies/Tor, o eliminar esos helpers si no se van a usar.
