# CazadorRecon v21.0

**Kit OSINT para Termux y Linux** - Limpio, organizado y con TikTok OSINT

> Usa estas herramientas solo con fines legitimos y respetando la privacidad y las leyes aplicables.

## Instalación

### Termux (Android)

```bash
pkg update && pkg install -y python git
git clone https://github.com/CazadorRecon/CazadorRecon-Termux.git
cd CazadorRecon-Termux
pip install -r requirements.txt

# Herramientas externas (opcionales, cada opcion avisa si falta alguna)
pip install sherlock-project maigret holehe
pkg install httrack
```

### Linux (Debian/Ubuntu y similares)

```bash
sudo apt update && sudo apt install -y python3 python3-venv python3-pip git httrack
git clone https://github.com/CazadorRecon/CazadorRecon-Termux.git
cd CazadorRecon-Termux
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Herramientas externas (opcionales)
pip install sherlock-project maigret holehe
```

`requirements.txt` instala las dependencias de Python: `requests`, `phonenumbers` y `holehe`.
(`holehe` tambien se usa como comando externo desde el menu.)

## Uso

```bash
python cazadorrecon.py            # abre el menu interactivo
python cazadorrecon.py --menu     # abre el menu interactivo
python cazadorrecon.py --phone +12025550123   # info de un telefono sin abrir el menu
python cazadorrecon.py --version
python cazadorrecon.py --help
```

En el menu interactivo, `Ctrl+C` o el fin de la entrada (EOF) cierran el programa limpiamente.

## Herramientas en el menú

| Opcion | Herramienta | Estado | Resultados |
|---|---|---|---|
| 1 | Sherlock | Requiere `sherlock` instalado | `results/sherlock/` |
| 2 | Maigret | Requiere `maigret` instalado | `results/maigret/` |
| 3 | Holehe (email) | Requiere `holehe` instalado | `results/holehe/` |
| 4 | WhatsApp OSINT | En desarrollo / pendiente | - |
| 5 | Telegram OSINT | En desarrollo / pendiente | - |
| 6 | TikTok OSINT | Genera y guarda la URL del perfil | `results/tiktok/` |
| 7 | Web Downloader (HTTrack) | Requiere `httrack` instalado | `results/websites/` |
| 8 | Info de Telefono | Integrado (`phonenumbers`) | `results/phone/` |
| 9 | Salir | - | - |

> Nota: en v21.0 se agrego Holehe como opcion 3, por lo que las opciones 3-8 anteriores se desplazaron un lugar.

## Pruebas

Las pruebas usan solo `unittest` de la biblioteca estandar (sin dependencias extra, funciona en Termux):

```bash
python -m unittest discover -s tests -v
```

## Notas del proyecto

Ver [NOTES.md](NOTES.md) para los cambios de esta actualizacion, limitaciones conocidas y el roadmap sugerido.

## Otras herramientas recomendadas

### PhoneInfoga (Excelente para números)
```bash
git clone https://github.com/sundowndev/phoneinfoga.git
cd phoneinfoga && pip install -r requirements.txt
```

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
