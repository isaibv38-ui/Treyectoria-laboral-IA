# Windows - Trayectoria laboral IA

Esta rama recupera la aplicación original Trayectoria-laboral (commit 2cc214233ac416a272977e7afd7cb90c9341d69c), añade OCR PP-OCRv6 para IMSS y revisión documental asistida. Conserva extractores, quincenas, conciliación, PEF, ISR, vistas y exportación CSV.

## Instalación

Python 3.12 de 64 bits, Git y PowerShell.

```powershell
git clone -b feat/motor-original-ia https://github.com/isaibv38-ui/Treyectoria-laboral-IA.git
cd Treyectoria-laboral-IA
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[imss]"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe app.py
```

Si ya clonó el repo: git fetch origin; git switch feat/motor-original-ia
(o git switch -c feat/motor-original-ia --track origin/feat/motor-original-ia si no existe localmente).
Instale de nuevo el proyecto como arriba.

SINAVID escaneado conserva Tesseract y el idioma spa (ver README original).
IMSS usa RapidOCR + ONNX en CPU, dos hilos y modelo Small en español.
La primera inferencia puede descargar modelos; prepare con un PDF ficticio,
sin información personal, y compruebe el funcionamiento sin red.
Para usar OCR anterior: pip install -e ".[imss-legacy]" y
$env:TRAYECTORIA_IMSS_OCR = "paddle".

## Modelo semántico local opcional (preferentemente 16 GB RAM)

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[imss,semantic]"
.\.venv\Scripts\hf.exe download intfloat/multilingual-e5-small --local-dir models/multilingual-e5-small --include "*.json" "*.safetensors" "*.model" "1_Pooling/*" "README.md"
.\.venv\Scripts\python.exe app.py
```

La descarga obtiene pesos públicos, no envía archivos laborales. El modelo
se carga desde disco con local_files_only y sin código remoto, usando dos hilos.
Para otro modelo compatible, configure TRAYECTORIA_AI_MODEL y
TRAYECTORIA_AI_PREFIX (vacío para modelos sin prefijo E5).
No se requiere GPU. No se han medido RAM ni tiempos en Windows.

## Uso

Cargar SINAVID y RUSP de una sola persona; IMSS opcional. La trayectoria
se construye automáticamente con la lógica original. En Discrepancias
se muestran IA_CANDIDATO_INSTITUCION e IA_CANDIDATO_VARIANTE_PUESTO.
Los puntajes son similitudes, no probabilidades; no se fusionan registros
automáticamente. Verifique las referencias contra archivos originales.
Para equivalencias institucionales acreditadas, copie config/equivalencias.example.json
a config/equivalencias.json, edite vigencia/justificación y marque aprobada.
Vuelva a cargar fuentes para aplicar catálogo. Las variantes de puesto se conservan
como avisos hasta que exista evidencia y una regla revisada. Exporte CSV.

## Alcance

Pruebas nuevas con OCR simulado y revisión de invariantes; no se han ejecutado
ni verificado inferencia real en Windows. No se integran todavía CatBoost,
GLiNER, Docling, Splink ni asistente generativo. No certifica identidad, empleo,
idoneidad ni nombramientos. Medir precisión con expedientes anonimizados
revisados antes de producción. No subir datos reales a GitHub.
