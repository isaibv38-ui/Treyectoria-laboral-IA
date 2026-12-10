# Trayectoria laboral IA

Versión basada en el motor original con revisión asistida y OCR local. **[Instalación y uso de IA](INSTALL.md)**. Las instrucciones históricas que siguen corresponden al repositorio original; para esta rama prevalece INSTALL.md.

# Trayectoria laboral SINAVID–RUSP–IMSS

Aplicación de escritorio en Python/Tkinter. Procesa archivos localmente, no requiere
una API externa ni carga expedientes a GitHub. Conserva los módulos de lectura PDF,
OCR, parser y tablas del proyecto isaibv38-ui/anonimizador (commit
366f61817fe939db6d4c9949d1e3921e22937716). Los módulos de análisis anteriores quedan
disponibles como legado, pero la interfaz usa el nuevo motor.

## Instalación en Windows

    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -e .
    .\.venv\Scripts\python.exe app.py

Tkinter se incluye normalmente en el instalador oficial de Python para Windows.
Para PDF escaneado, instalar Tesseract OCR y el idioma español (spa); si no está
en PATH, configurar TESSERACT_CMD con la ruta al ejecutable. Sin Tesseract, los
PDF digitales siguen siendo compatibles. Revisar las advertencias de OCR.

## Interfaz

- Cargar SINAVID: PDF. Tabla de institución, pagaduría, inicio, término y sueldo
  básico. Botón de exportación independiente.
- Cargar RUSP: CSV, XLSX o XLS (primera hoja). Vista de quincenas originales con
  columnas laborales, número de fila fuente y remuneraciones. Botón independiente.
  Las columnas de identidad personal no se muestran ni se exportan en esta vista.
- Al disponer de ambas fuentes, se calcula automáticamente la trayectoria y
  aparecen las tablas de trayectoria, eventos, discrepancias y evidencia, cada una
  con su botón de exportación. No hay botón manual para conciliar.
- Cargar IMSS (opcional): Constancia de Semanas Cotizadas en PDF, vista y CSV
  independientes. Con IMSS se genera la trayectoria aunque solo se haya cargado
  esta fuente o IMSS y una de las otras dos. Si no se carga IMSS, el flujo
  anterior de SINAVID + RUSP se conserva.

### Presentación y ortografía

Las etiquetas descriptivas (institución, pagaduría, puesto, UR y tipos de
plaza, personal, función y contratación) se muestran con mayúsculas y
minúsculas; los conectores se mantienen en minúscula y las siglas conocidas
en mayúscula. Un diccionario local en presentation/text_format.py corrige
tildes y errores frecuentes del vocabulario administrativo. No es un corrector
general: no reemplaza por similitud nombres desconocidos; las siglas no
reconocidas de más de tres letras pueden requerir incorporar una excepción.
No cambia el texto usado para conciliar, calcular ISR ni los valores de
fechas, salarios, códigos, referencias, evidencia u observaciones.
El CSV de Trayectoria contiene las etiquetas formateadas. En las vistas de
extracción, el botón Exportar datos originales CSV conserva los valores
extraídos sin corrección de presentación. Las tablas de Eventos,
Discrepancias y Evidencia permanecen intactas.

CSV con UTF-8 BOM y fechas ISO. No se reemplazan archivos existentes.
Los datos se mantienen en memoria; no subir expedientes ni exportaciones al repo.

## IMSS y PaddleOCR

El módulo imss toma como referencia el parser js/modules/imssIntegration.js
de isaibv38-ui/Extractor_RUSP. Usa PyMuPDF para páginas digitales y PaddleOCR
en español (PP-OCRv5, CPU) para páginas escaneadas o con texto insuficiente.
La detección es por página. Se guarda el número de página y se advierte cuando
el reconocimiento tiene cajas con baja confianza. La precisión requiere revisar
constancias representativas; un umbral de texto no garantiza detectar toda
capa incompleta. No se convierte el documento en imagen si el texto basta.

Para activar OCR IMSS en Windows con Python 3.12 de 64 bits:

    .\.venv\Scripts\python.exe -m pip install -e ".[imss]"
    .\.venv\Scripts\python.exe -c "import paddle; paddle.utils.run_check()"

Las versiones fijadas son PaddleOCR 3.3.2 y PaddlePaddle 3.2.2.
La primera inicialización puede descargar modelos y requiere acceso autorizado
a sus servidores; las imágenes del documento se pasan como matrices locales,
no a una API. Para operación aislada aprovisione los modelos por adelantado y
configure IMSS_OCR_DET_MODEL_DIR, IMSS_OCR_REC_MODEL_DIR e
IMSS_OCR_ORI_MODEL_DIR. Mantenga Tesseract para SINAVID. PDF IMSS digital
no necesita el extra; si se necesita OCR y falla, no se omite la página en
silencio. Instale y pruebe en el equipo de destino antes de uso institucional.

Los registros IMSS (patrón, registro patronal, entidad, alta, baja y SBC)
se agregan después de la conciliación existente, ordenados de antiguo a
reciente, sin deduplicar ni fusionar fuentes. Se conservan fechas exactas
y SBC, no se infiere sector ni puesto y no se calcula sueldo neto IMSS.
Solo una vigencia explícita se presenta como A LA FECHA; una fecha de baja
ilegible o ausente se deja vacía con advertencia. Los campos incompletos
se conservan para revisión. Los datos generales (NSS, CURP, nombre, fecha
de emisión y semanas) se mantienen en memoria; no se exportan como parte de
la trayectoria ni se verifica identidad. La evidencia y las discrepancias
identifican los registros IMSS mediante referencias I1, I2, etc.

## Reglas principales

| Reporte RUSP | Inicio ajustado | Término ajustado |
|---|---|---|
| Q1 | 16 del mes anterior | Último día del mes anterior |
| Q2 | 01 del mismo mes | 15 del mismo mes |

Se consideran meses de diferente duración y años bisiestos. No se rellena una
quincena ausente ni se fusionan reingresos solo por similitud salarial.
Las fechas nominales, ajustadas y propuestas permanecen en la evidencia.

Se agrupan estados RUSP continuos según institución, puesto normalizado, nivel,
tipo de plaza, personal y contratación. Cambios aislados de alta, código, UR,
función o remuneración se conservan como eventos, no como nuevos nombramientos.
Se mantienen cambios de una sola quincena para revisión y superposiciones.

Si una fecha de alta nueva coincide con un corte SINAVID en un episodio
institucional inequívoco, se propone ajustar el límite, sin cruzar otro estado,
una quincena faltante ni resolver a la fuerza reportes simultáneos. Sin corte
coincidente se conserva la fecha ajustada y se reporta el alta como candidata.
Cuando un corte SINAVID no se acompaña de información RUSP, se registra como
evento, nunca se inventa un nombre de puesto.

El sueldo de cada bloque es sueldo_base_tab + compensacion_garantizada de una
misma fila de su última quincena original, no el máximo ni el promedio.
Si falta un componente, el resultado queda vacío. Si hay filas de cierre
incompatibles, se conserva la discrepancia y no se elige arbitrariamente.
Si solo existe SINAVID, se usa el último sueldo básico cotizable del tramo.
Los dos conceptos de sueldo están etiquetados por separado.

### Sueldo neto de RUSP

La tabla de Trayectoria y su CSV conservan todas las columnas originales y
agregan únicamente Sueldo neto, inmediatamente después de Sueldo.
Solo se calcula cuando Concepto sueldo indica RUSP: sueldo base + compensación,
incluso si el tramo también tiene evidencia SINAVID. Se usa el importe de
Sueldo como ingreso gravable mensual y F-Fin como fecha para seleccionar el
año fiscal (2014–2026) y la vigencia del subsidio. Para A LA FECHA se usa exclusivamente la fecha ajustada de la fila salarial RUSP elegida y registrada en evidencia. Sin fecha válida, tarifa disponible o sueldo válido, el neto queda vacío. Para
sueldos SINAVID también queda vacío. El cálculo se realiza en la presentación
con el módulo calculadora_isr, sin alterar el motor ni el sueldo bruto.
El neto es una estimación que solo considera ISR y subsidio, no otras
deducciones ni el ISR acumulado del tramo.

Las cotizaciones simultáneas se preservan; un período sin registros no demuestra
desempleo. La tabla final y su CSV se ordenan por F-Ini descendente, con fechas
desconocidas al final. Los identificadores y referencias originales se conservan.
Para SINAVID abierto se usa la fecha del sistema como corte de cálculo, no como
fecha de emisión. Si el episodio abierto coincide con un único estado de la
última quincena RUSP, sin conflicto ni interrupción y con cobertura del registro
abierto, se une la cola SINAVID contigua al último tramo conciliado. Se conserva
el puesto y sueldo de RUSP y se muestra A LA FECHA como vigencia de cotización,
no como prueba de permanencia en el puesto. Observaciones y evidencia conservan
la última fecha RUSP documentada; si hay ambigüedad, se mantienen los tramos
separados y se registra VIGENCIA_SINAVID_NO_VALIDADA.

### Normalización de textos y presentación

Las claves de comparación de RUSP y SINAVID utilizan un módulo común:
minúsculas, espacios simples, puntos y comas como separadores, eliminación
de tildes y correcciones de errores de escritura explícitas. La ñ se conserva.
Se aplican a instituciones, puestos, pagadurías y atributos descriptivos,
incluidas las equivalencias institucionales y el análisis SINAVID de movimientos.
Se preservan las reglas existentes de género del nombre del puesto. Las fechas,
importes, identificadores, códigos presupuestales y niveles tabulares no
pierden sus signos; los encabezados Excel conservan su tratamiento específico.
No se usa similitud difusa para crear vínculos. Una coincidencia de texto no
basta para fusionar períodos: siguen vigentes las reglas de continuidad y
conflictos del motor consolidado.

La tabla de Trayectoria y su CSV muestran textos con espacios simples, tildes,
correcciones conocidas y formato institucional. Las siglas, abreviaturas
y signos significativos se respetan. No se reescriben los registros de origen
ni la evidencia y las exportaciones originales de cada fuente no reciben
estas correcciones. El diccionario no garantiza corregir nombres desconocidos
y no requiere internet ni dependencias nuevas.

### Catálogo histórico PEF (2000–2026)

Se incluye el JSON suministrado en
config/catalogo_historico_ramos_pef_2000_2026.json, con metadatos, notas y fuentes.
La aplicación lo carga localmente desde config/ (también junto al ejecutable).
Si no existe o no es válido, la trayectoria conserva las reglas anteriores y
registra CATALOGO_PEF_NO_DISPONIBLE. No requiere internet ni dependencias nuevas.
Al distribuir un EXE, incluir ese archivo en su carpeta config/.

La homologación compara el nombre/siglas y los alias institucionales explícitos
con la clave de ramo y el ejercicio **original** del reporte RUSP; para SINAVID
comprueba los años reales del intervalo de cotización coincidente.
Solo se crea un vínculo adicional si ambos nombres identifican inequívocamente
la misma entrada histórica, la clave RUSP concuerda y hay intersección temporal.
Los ramos generales y las agrupaciones 01, 03 y 47 no generan vínculos automáticos
por catálogo. Las equivalencias aprobadas tienen prioridad y pueden restringir
vínculos. Las coincidencias PEF se documentan en Observaciones (confiabilidad B
si no existe una ambigüedad adicional); las denominaciones históricas, huecos,
ramos distintos y correspondencias no inequívocas se muestran como
CANDIDATO_HOMOLOGACION_PEF, sin fusión automática.
La clave presupuestaria no identifica por sí sola al empleador; el catálogo no
establece fechas legales exactas de reorganización ni certifica continuidad
laboral. No se modifica la agrupación de puestos RUSP, los episodios SINAVID,
las fechas, sueldos, ISR ni OCR. Los datos de fuente se mantienen.

La comparación institucional es exacta tras normalizar texto; SFP/SABG con
ramo 27 se trata como una correspondencia de trabajo marcada para verificación.
Se puede configurar config/equivalencias.json a partir de la plantilla revisada;
las equivalencias explícitas tienen prioridad y no se añade una tercera entrada.

## Alcance y limitaciones

Esta es una primera implementación conservadora, no una certificación de
nombramientos. A/B/C/D/E son categorías cualitativas de evidencia, no porcentajes
de precisión. La interfaz no verifica identidad: cargar archivos de una sola
persona. La coincidencia de fechas no acredita por sí sola el puesto. Las
variantes de nombres se normalizan de forma limitada; equivalencias nuevas
requieren revisión. Los estados incompletos y las discrepancias ambiguas pueden
producir tramos candidatos separados, no necesariamente empleos distintos.
El análisis salarial por porcentaje solo produce indicios para revisión, no
es un umbral de ascenso. No compara directamente sueldo SINAVID con total RUSP.

## Pruebas

    .\.venv\Scripts\python.exe -m unittest discover -s tests -v

Las pruebas usan datos ficticios. No se incorporan expedientes reales al repositorio.
La exactitud estadística requiere trayectorias validadas de manera independiente.
