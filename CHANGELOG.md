# Historial de cambios

## [3.0.0] - 2026-12-16

Version propietaria. El software pasa de licencia MIT a "todos los derechos
reservados" y el historial del repositorio se consolida en una sola version.

- Nueva licencia propietaria (`LICENSE`), Contrato de Licencia de Usuario Final
  (`EULA.txt`) y avisos de componentes de terceros (`THIRD_PARTY_NOTICES.txt`).
- El instalador de Windows muestra el EULA antes de instalar e incluye los avisos.
- Los catálogos de licencia se incluyen dentro del ejecutable.
- Dependencias revisadas: Python (PSF-2.0), Tcl/Tk (BSD-style), PyInstaller
  (GPL-2.0 con Bootloader Exception), pypdf (BSD-3-Clause) e Inno Setup. Todas
  permiten el uso comercial; se conservan sus avisos.
- La versión anterior bajo MIT sigue disponible para quien ya la obtuvo: una
  relicencia no revoca los derechos ya concedidos.

## [2.0.0] - 2026-12-15

Reescritura completa del subsistema de busqueda. El motor de compatibilidad, el
formato del CSV, las migraciones y la interfaz se conservan; `fuentes/` y
`consultas.py` se eliminan. Los datos existentes se migran solos con respaldo.

### Motor de busqueda v2 (`buscador/busqueda/`)

- **Planificador** (`planificador.py`): consultas fijas + rotacion diaria + `sinonimos`,
  ubicaciones rotativas de LinkedIn (2 por corrida, 5 en 3 dias), prioridad por
  pagina y presupuesto de peticiones por fuente.
- **Ejecutor** (`ejecutor.py`): fuentes en paralelo con una conexion por host,
  corte tras paginas sin URLs nuevas, limites de paginas de la API, aislamiento de
  errores, cancelacion cooperativa y eventos de progreso JSON.
- **HTTP unico** (`http.py`): cookies por host, 1 req/s configurable, reintentos con
  espera exponencial y jitter, `Retry-After` con tope, 429/999 como bloqueo,
  403 en el circuit breaker, 404/410 como host sano, cache en memoria y condicional.
- **Cache ETag/Last-Modified** en disco con TTL y poda (`cache.py`).
- **Estado persistente** (`estado.py`): cursores por fuente/consulta/ubicacion, URLs
  vistas, bloqueos con vencimiento y recuperacion ante JSON corrupto.
- **Metricas** (`metricas.py`): peticiones, codigos, bytes, latencia, ofertas, nuevas,
  duplicadas, avisos y errores por fuente; JSONL diario en `metricas/`.
- **Normalizacion y dedup** (`normalizar.py`): URL canonica sin parametros de
  seguimiento, titulo/empresa/ubicacion normalizados y fusion conservadora con
  prioridad de fuente (LinkedIn primero).
- **Herramientas sin red** (`informe.py`): `--auditar` y `--replay`; `--diagnostico`
  vive en la API del motor.

### Seis portales

- Se mantienen **LinkedIn, Computrabajo, Trabajo.org y FindJob24h** con adaptadores
  nuevos y se suman **elempleo** (API JSON con token anti-falsificacion y cookies) y
  **Tecoloco** (listado `.job-card` con paginacion).
- Cada adaptador hereda de `adaptadores/base.py`; un portal caido no afecta a los demas.
- Si una pagina no trae tarjetas se registra una alerta, salvo que el portal diga
  explicitamente que no hay resultados.

### Comparacion real contra v1.1.0

Corrida A/B del mismo dia y perfil reducido (6 consultas, 2 ubicaciones, 1 pagina;
Trabajo.org bloqueado con 429 en ambas corridas):

| Metrica | v1.1.0 (4 portales) | v2.0.0 (6 portales) |
|---|---|---|
| Ofertas unicas relevantes en el CSV | 55 | 72 (+31 %) |
| Peticiones | 28 | 39 |
| Duracion | 21,4 s | 30,5 s |

- **Aporte marginal**: elempleo +7 ofertas unicas (12 % sobre los 4 portales) y
  Tecoloco +8 (14 %); ambos superan el criterio del 10 %.
- LinkedIn aporto las mismas 31 ofertas en ambas corridas con las mismas peticiones
  de la ventana comparada; con el perfil completo baja de ~510 a <=250 peticiones
  porque rota 2 ubicaciones por corrida en vez de recorrer las 5.

### Actualizaciones

- **Windows**: se mantiene el instalador de Inno Setup en Archivos de programa
  (con UAC); actualiza en su sitio por `AppId` y nunca toca `%APPDATA%`.
- **Linux**: el paquete se extrae con validacion de rutas, se prueba el ejecutable
  con `--version`, se respalda una generacion, se reemplaza el binario de forma
  atomica, se actualiza el lanzador, se retira el codigo fuente viejo y se relanza
  la app. Si el binario instalado no arranca, se restaura binario, lanzador y fuente.
- La descarga conserva la extension del asset (`.exe`, `.tar.gz`): Windows puede
  ejecutar el instalador y Linux reconoce el paquete.
- Nuevo modulo `instalacion.py`: detecta modo (binario/fuente), prefijo, lanzador
  y marcador `.instalado`; una copia de desarrollo nunca se actualiza sola.

### Configuracion y migraciones

- `VERSION_CONFIG` sube a **5**. Nuevas claves: seccion `busqueda`
  (`peticiones_por_segundo`, `timeout_segundos`, `reintentos`, `cache_etag`,
  `cache_horas`, `ubicaciones_por_corrida`, `bloqueo_horas`, `max_paginas_elempleo`,
  `max_paginas_tecoloco`, `progreso_json` y `presupuesto` por fuente) y `sinonimos`.
- La migracion v5 conserva el perfil: solo normaliza y completa lo que falte.
- Presupuesto por defecto: LinkedIn 250, Computrabajo 120, Trabajo.org 80,
  FindJob24h 80, elempleo 100, Tecoloco 80.

### Interfaz

- Durante la busqueda la barra avanza por tarea y el boton **Cancelar** detiene la
  corrida (bandera cooperativa y terminate de respaldo a 1,5 s).
- Textos nuevos en espanol e ingles para progreso, cancelacion y resumen.

### Limpieza

- Eliminados `buscador/fuentes/`, `buscador/consultas.py` y sus pruebas.
- `main.recolectar` queda como fachada del motor v2; el embudo (dedup, puntaje,
  zonas, CSV, reporte, historial) sigue en `main.py`.
- `verificar.py` usa el cliente HTTP del motor nuevo.

### Pruebas

- **289 pruebas** en verde (2 omitidas sin pantalla): planificador, normalizacion y
  dedup, adaptadores con fixtures de los 6 portales, HTTP con transporte falso,
  ejecutor con sesiones falsas, estado/metricas, integracion con servidor HTTP local,
  informe/replay y las suites existentes de la app.
- `ruff` limpio y `compileall` sin errores.

## [1.1.0] - 2026-12-15

Esta version cambia el motor de compatibilidad, generaliza el perfil, endurece la
zona y amplía la cobertura de las cuatro fuentes. Los datos existentes se migran
solos con respaldo.

### Motor de compatibilidad

- **Escala ponderada de 100 puntos** (antes: puntos enteros sobre `meta_puntos`, que
  solo producía 0/25/50/75/100). Ahora: ancla 40, evidencia fuerte 30 (máximo 2),
  media 20 (máximo 2), contexto 10 (máximo 3) y castigo -15.
- **Regla de evidencia**: sin una coincidencia específica del área el máximo es
  **64 %**; con ancla el mínimo es **40 %**. Así el 65 % separa "tiene evidencia del
  área" de "solo rol genérico".
- **`palabras_genericas`**: sustantivos de rol ("técnico", "analista", "sistemas"...)
  que no prueban pertenencia al área. Configurable por perfil.
- **`palabras_excluidas_ambiguas`**: "Customer Support" se descarta, pero "IT Customer
  Support" no, porque "IT" es evidencia independiente. La comprobación no se solapa
  con la propia frase excluida.
- **Sectores mixtos**: "Técnico de Cableado Estructurado y Obra Civil" se conserva
  como Relacionada; "Soporte Técnico para Aire Acondicionado" se descarta.
- **`tope_senior` configurable**: los puestos senior se quedan en Relacionada solo si
  el perfil lo pide (útil para TI; opcional para RRHH).
- **Anclas múltiples**: ya no se pierde la segunda ancla del título ("IT Customer
  Support Specialist" usaba solo "support"; ahora también "IT").

### Perfil general (sin hardcodear TI)

- Nuevas claves: `pais`, `ubicaciones_excluidas`, `palabras_genericas`,
  `palabras_excluidas_ambiguas`, `tope_senior`.
- Mensajes neutrales: "sin enfoque del perfil" y familia **General** (antes "Otro TI").
- El motor no conoce ningún área: todo el vocabulario vive en el perfil. El perfil de
  ejemplo sigue siendo TI, pero sirve para RRHH, call center u otra área cambiando
  las listas.

### Zona compartida

- Nuevo módulo `zonas.py`: la búsqueda y la tabla usan la misma regla (antes la
  búsqueda concatenaba título + ubicación y la tabla solo la ubicación).
- `pais` ("Costa Rica" por defecto) se acepta solo cuando la ubicación no trae otra
  ciudad/provincia; "San Jose, CA" se descarta con `ubicaciones_excluidas`.
- Las marcas de remoto no cuentan como ciudad.

### Cobertura y fuentes

- 38 consultas en el catálogo; por defecto corre todas (`consultas_por_corrida: 0`),
  con 3 páginas por consulta y 5 ubicaciones de LinkedIn.
- Retención de ofertas: 30 días (antes 15).
- **LinkedIn**: backoff creciente ante 429/999 y corte de la fuente tras varios
  bloqueos seguidos.
- **Computrabajo**: corta la paginación cuando la página no aporta URLs nuevas.
- **FindJob24h**: muestrea varios lotes (su listado devuelve lotes distintos en cada
  petición); ya no prefiltra al raspar.
- **Trabajo.org**: hasta 8 páginas por zona y sin prefiltro temprano; el motor ve
  todas las ofertas al final.
- **Deduplicación**: prioridad a LinkedIn, clave (título, empresa, ubicación) y fusión
  de campos faltantes en vez de perder la oferta.
- **`vistas.json`** se poda por fecha para que no crezca sin límite.

### Interfaz

- Chip **Afines** por defecto (Compatibles + Relacionadas); también se aplica en
  *Limpiar filtros*.
- Traducciones nuevas (`chips.afines`) en español e inglés.

### Configuración y migraciones

- `VERSION_CONFIG` sube a **4**.
- La migración v4 solo actualiza los valores que seguían en el defecto anterior
  (umbral 70, retención 15, 1 página, 16 consultas) y las ubicaciones de LinkedIn
  antiguas; no pisa listas personalizadas.
- `config.example.json` se regenera desde `DEFECTO_CONFIG` y queda sincronizado.
- `meta_puntos` se conserva como clave heredada: la escala nueva es fija de 100.

### Pruebas y QA

- **263 pruebas** en verde (2 omitidas por falta de pantalla).
- QA manual con 45 títulos etiquetados, perfil TI:
  - Afines (Compatibles + Relacionadas): precisión 94 % → **100 %**, recall 68 % →
    **100 %**.
  - Solo Compatible: precisión 92 % → **100 %**, recall 55 % → **64 %**.
  - "Técnico en Sistemas Automotrices": 75 % Compatible → **0 % Descartada**.
  - "Técnico TI" y "Analista de TI": 25 % Descartada → **70 % Compatible**.
- Corrida de humo real: 57 ofertas crudas → 15 nuevas, 0 falsos positivos en la
  revisión manual.

### Notas de actualización

- La migración guarda una copia en `backups/` antes de tocar el config.
- Si personalizaste umbrales, retención o páginas, la migración **no** los cambia.
- Para volver a la versión anterior, restaura la copia de `backups/` y el ejecutable
  anterior.

## [1.0.1]

Version publicada anteriormente (logo vectorial, accesos directos y paquete completo).
