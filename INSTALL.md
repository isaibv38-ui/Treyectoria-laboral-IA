# Instalación Windows

PowerShell, Python 3.12 de 64 bits y Git.

```powershell
git clone --branch feat/trayectoria-ia-local https://github.com/isaibv38-ui/Treyectoria-laboral-IA.git
cd Treyectoria-laboral-IA
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe app.py
```

Cargar RUSP XLSX con encabezados en primera fila, o SINAVID/IMSS PDF. Capturar periodos PDF verificando el texto extraído. Analizar y exportar. Un solo expediente por sesión. No subir documentos al repositorio. No se calcula ISR ni se aplica la lógica histórica de otro proyecto. La convención provisional de quincenas es 1 = días 1–15, 2 = días 16–fin; verificar antes de usar.

Opcional: instalar requirements-ai.txt para API de comparación semántica y entrenamiento CatBoost. Estos módulos no están conectados a la interfaz y necesitan modelo local autorizado y ejemplos etiquetados. OCR puede necesitar descargar pesos en primera ejecución; comprobar compatibilidad de modelos e idioma y probar sin conexión antes de usar datos reales. No se han validado dependencias en Windows ni formatos reales. Docling, GLiNER, Splink y Qwen quedan pendientes. No usar para decisiones laborales automáticas.
