# Mapa del código

Guía para entender qué hace cada archivo y en qué orden se ejecuta todo.
Léela con el README al lado: aquí está el **cómo**, allá el **qué**.

## Vista general

```
                        ┌──────────────────────────────┐
                        │  config.json  (tu perfil)    │
                        │  zonas, palabras, dias...    │
                        │  umbrales de compatibilidad  │
                        └──────────────┬───────────────┘
                                       │ se lee al inicio
                                       ▼
 8:00 am ──► buscar.cmd ──► main.py :: main()
                                   │
              ┌────────────────────┼────────────────────┐
              ▼                    ▼                    ▼
       1. migrar_datos     2. recolectar         3. pasa_filtros
          (rutas.py +        (en paralelo,        (compatibilidad
           main.py:           consultas rotadas)   + zonas.en_zona)
           versiones con           │
           respaldo)               ▼
                          ┌──────────────────────────────────────┐
                          │ busqueda/ (6 portales)               │
                          │ planificador → ejecutor → http       │
                          │ adaptadores/* + estado + metricas    │
                          └──────────────────────────────────────┘
                           1 req/s por host, ETag, cursores, breaker
              │
              ├─ 4. deduplicar (URL / titulo+empresa+ubicacion)
              ├─ 5. escribir_csv (nuevas) ──► ofertas.csv
              ├─ 6. verificar.py (cerradas → lista negra)
              ├─ 7. escribir_reporte ──► reporte.html
              └─ 8. toast / correo / historial.log

usuario ──► Abrir Ofertas.cmd ──► app.py (ventana Tkinter)
                                      │
        ┌─────────────────────────────┼───────────────────────────────┐
        ▼                             ▼                               ▼
  "Buscar ahora" ──► subprocess    chips/filtros ──► filtrar()    menu ⋮ ──► dialogos
  main.py (o --buscar si la app     + ordenar()                 (VentanasMixin)
  esta empaquetada)                    │                            │
        │                              ▼                            ├─ perfil / CV / perfil JSON
        └─ salida por cola ──► tabla   pintar()                      ├─ preferencias / idioma
                                                                     ├─ postulados / lista negra
                                                                     └─ buscar actualizaciones ──► GitHub
 escrituras ──► almacen.py (temporal + os.replace + backups) + bloqueo.py
 secreto SMTP ──► secretos.py (DPAPI; permisos 0600 fuera de Windows)
 empaquetado ──► buscador.spec (PyInstaller) + instalador.iss (Inno Setup) + empaquetado/instalar.py
```

## Archivo por archivo

| Archivo | Qué hace | Funciones clave |
|---|---|---|
| `app.py` | Ventana principal: ensambla `Aplicacion` (hereda `VentanasMixin`) con tabla, chips, filtros, hilos y auto-búsqueda; entra con `--buscar`/`--version` cuando está empaquetada | `Aplicacion._construir`, `_leer_filtros`, `pintar`, `accion_buscar`, `_correr_hilo`, `comando_busqueda`, `main_entrada` |
| `interfaz/helpers.py` | Funciones puras y de estado, sin Tkinter: filtros, orden, resúmenes, estadísticas, estado de UI, perfil exportable y lectura de CV | `filtrar`, `ordenar`, `resumen_ofertas`, `calcular_estadisticas`, `proponer_palabras`, `leer_cv` |
| `interfaz/ventanas.py` | Diálogos en `VentanasMixin`: perfil, preferencias, postulados, lista negra, estadísticas, bienvenida, atajos y actualizaciones | `accion_perfil`, `accion_preferencias`, `accion_postulados`, `accion_negra`, `accion_actualizar` |
| `idioma.py` | Carga catálogos JSON y traduce; español por defecto y fallback al español | `normalizar_idioma`, `cargar_catalogo`, `t` |
| `idioma/es.json` + `idioma/en.json` | Catálogos de textos de la interfaz: español (base) e inglés beta | — |
| `actualizaciones.py` | Consulta GitHub Releases, elige el paquete, descarga con hash e instala: Windows lanza Inno Setup; Linux reemplaza el binario, actualiza el lanzador, retira la fuente y relanza, con rollback | `partir_version`, `hay_actualizacion`, `consultar_ultima`, `elegir_asset`, `descargar`, `aplicar`, `aplicar_linux` |
| `instalacion.py` | Detecta modo (binario/fuente), prefijo, lanzador y marcador; genera el script del lanzador | `modo`, `prefijo`, `gestionada`, `contenido_lanzador` |
| `main.py` | El cerebro: config (migraciones hasta v5), datos, filtros, meta diaria y la corrida completa; `recolectar` es una fachada del motor v2 | `main`, `normalizar_config`, `cargar_config`, `pasa_filtros`, `recolectar`, `deduplicar`, `postulaciones_hoy` |
| `busqueda/__init__.py` | API publica del motor v2: `recolectar`, `diagnostico`, `plan_de_corrida` y `cancelador` | `recolectar`, `diagnostico` |
| `busqueda/planificador.py` | Consultas del dia (fijas + rotacion + sinonimos), ubicaciones rotativas, prioridad y presupuesto por fuente | `consultas_para`, `ubicaciones_rotativas`, `planificar` |
| `busqueda/ejecutor.py` | Corre fuentes en paralelo, mide cada tarea, corta paginas sin novedades, cancela y emite progreso JSON | `ejecutar`, `Progreso` |
| `busqueda/http.py` | Cliente HTTP unico: cookies, rate limit, reintentos+jitter, `Retry-After`, 429/403, circuit breaker y cache condicional | `Sesion.pedir`, `descargar`, `pausar` |
| `busqueda/cache.py` | Cache ETag/Last-Modified en disco con TTL y poda | `CacheHTTP` |
| `busqueda/estado.py` | Cursores por consulta/ubicacion, URLs vistas, bloqueos y recuperacion ante corrupcion | `EstadoBusqueda` |
| `busqueda/metricas.py` | Contadores por fuente y JSONL diario | `Metricas`, `leer_ultimas` |
| `busqueda/normalizar.py` | URL canonica, texto limpio, clave difusa y dedup con prioridad de fuente | `url_canonica`, `clave_difusa`, `deduplicar` |
| `busqueda/informe.py` | Herramientas sin red: auditoria de puntajes y replay de HTML guardado | `auditar`, `replay` |
| `busqueda/adaptadores/base.py` | Contrato comun: planificar, URL, obtener, parsear; utilidades de fecha y JSON-LD | `Adaptador`, `campo` |
| `busqueda/adaptadores/*.py` | Un adaptador por portal: LinkedIn, Computrabajo, Trabajo.org, FindJob24h, elempleo (API JSON con token) y Tecoloco | `planificar`, `parsear` |
| `compatibilidad.py` | Puntúa cada oferta con una escala ponderada de 100 (ancla 40, fuerte 30, media 20, contexto 10, castigo −15), aplica evidencia y exclusiones ambiguas; prefiltro Aho-Corasick antes de los regex | `puntuar`, `categoria_de`, `_generica`, `_es_mixto`, `_coinciden` |
| `compatibility_engine.py` | Motor Aho-Corasick: busca todas las palabras de un grupo en una pasada O(n+m) | `AhoCorasickEngine.search`, `search_compatibility` |
| `puestos.py` | Exige un ancla del perfil en el título y etiqueta el enfoque (Soporte, Redes, Infraestructura, Campo, Aplicaciones, Seguridad o General) | `clasificar`, `familia_de`, `anclas` |
| `zonas.py` | Regla única de zona, país y remoto, compartida por la búsqueda y la tabla | `en_zona`, `es_remoto` |
| `rutas.py` | Carpeta de datos/config del usuario por sistema, `BUSCADOR_DATA` y migración de datos viejos | `directorio_datos`, `directorio_config`, `migrar_datos_legados` |
| `texto.py` | Utilidades compartidas: sin acentos, compilación de patrones y clave de URL | `sin_acentos`, `compilar`, `clave_url` |
| `postulados.py` | Fichas de puestos postulados: datos, descripción extraída del anuncio y notas | `guardar_postulado`, `extraer_descripcion`, `cargar_postulados` |
| `almacen.py` | Escrituras atómicas, lectura segura, backups y rotación de logs | `escribir_json_atomico`, `escribir_csv_atomico`, `copia_seguridad`, `rotar_log` |
| `bloqueo.py` | Evita que la app y la tarea programada escriban a la vez | `proceso` |
| `secretos.py` | Cifra la clave SMTP con DPAPI de Windows | `cifrar`, `descifrar`, `disponible` |
| `verificar.py` | Detecta ofertas cerradas con evidencia positiva y las retira; no repite las revisadas hoy | `obtener`, `estado_oferta`, `verificar_ofertas` |
| `eliminar.py` | Borrado por terminal (menú o `--dias N`) | `purgar`, `menu`, `main` |
| `notificar.py` | Aviso de escritorio (Windows/Linux/macOS) y correo SMTP opcional | `toast`, `enviar_correo` |
| `version.py` | Versión de la aplicación | `__version__` |
| `empaquetado/instalar.py` | Instalador de un solo uso: fusiona datos, instala, retira copias viejas con respaldo y se desactiva | `fusionar_datos`, `listar_copias_viejas`, `main` |
| `instalador.iss` | Instalador de Windows (Inno Setup): instala en Archivos de programa (UAC) sin tocar los datos | — |
| `buscador.spec` | Receta de PyInstaller: ejecutable único con `config.example.json` e idiomas como datos | — |
| `docs/` | Capturas de la app y logo (PNG/SVG) | — |
| `tests/` | Pruebas unitarias (unittest, sin instalar nada) | `test_main`, `test_migraciones`, `test_app_helpers`, `test_app_gui`, `test_compatibilidad`, `test_busqueda_*`, `test_almacen`, `test_bloqueo`, `test_secretos`, `test_compatibility_engine`, `test_idioma`, `test_actualizaciones`, `test_instalador`, `test_version` |
| `.github/workflows/ci.yml` | CI: ruff, compilación, pruebas y cobertura en Windows/Ubuntu (3.10/3.12/3.14); empaquetado PyInstaller + Inno y release al tag `v*` | — |
| `pyproject.toml` | Metadatos y configuración de ruff/cobertura | — |
| `config.json` | Tu perfil: zonas, palabras, días (carpeta de configuración del usuario) | — |
| `config.example.json` | Plantilla sincronizada con `DEFECTO_CONFIG` (config v5: seccion `busqueda` y `sinonimos`) | — |

Cada adaptador expone **el mismo contrato** (`planificar`, `url`/`obtener`, `parsear`)
y devuelve `Oferta` normalizadas. El planificador decide que pedir, el ejecutor
aplica presupuesto y limites, y `main.py` sigue siendo el dueno del embudo: dedup,
puntaje, zonas, CSV y reporte.

## El flujo de `main()`

0. **`rutas.migrar_datos_legados`** y **`bloqueo.proceso`** — trae datos de versiones
   anteriores y toma el bloqueo de `.buscador.lock` para que la app y la tarea
   programada no escriban a la vez.
1. **`cargar_config`** — lee el perfil, migra formatos viejos (con respaldo completo),
   lo normaliza y cifra la clave SMTP si estaba en texto plano. Si el formato es de
   una versión futura, lanza `DatosDeVersionFutura` y no toca nada.
2. **`purgar_ofertas(dias)`** — saca del CSV lo viejo (las borradas pasan a lista
   negra); antes de escribir guarda una copia en `backups/`.
3. **`recolectar(cfg)`** — fachada de `busqueda.recolectar`: el planificador arma
   tareas para los 6 portales y el ejecutor las corre en paralelo (una conexión por
   host), con presupuesto, cursores, caché ETag y corte tras páginas sin novedades.
   LinkedIn rota 2 ubicaciones por corrida; Trabajo.org recorre zonas; Computrabajo,
   FindJob24h, elempleo y Tecoloco tienen su adaptador. Si una fuente falla, las
   demás siguen y la métrica queda en `metricas/`.
4. **`pasa_filtros`** — exige un ancla del perfil en el título, descarta otros
   rubros/roles, aplica la escala ponderada (ancla 40, fuerte 30, media 20, contexto
   10, castigo −15), limita a 64 sin evidencia específica, etiqueta la familia y
   revisa zona/remoto con `zonas.en_zona`.
5. **`deduplicar`** — quita repetidas por URL o por (título, empresa, ubicación),
   da prioridad a LinkedIn y fusiona los campos que falten.
6. **`escribir_csv`** — agrega las nuevas (ya vistas o en lista negra, no).
7. **`verificar_ofertas`** (si `verificar_en_busqueda`) — revisa ofertas viejas
   saltando las ya verificadas hoy.
8. **`escribir_reporte`** — regenera `reporte.html` con Compat y Enfoque.
9. **`guardar_vistas` + `registrar`** — marca vistas y escribe el embudo, el reparto
   por enfoque, motivos de descarte y duración en `historial.log`; `vistas.json` se
   poda por fecha.
10. **Avisos** — `toast` del sistema y correo si `correo.activo`.

## La clase `Aplicacion` (`app.py`)

`Aplicacion` hereda de `VentanasMixin`: la ventana principal conserva la tabla, los
chips, los filtros, los hilos y la búsqueda automática; los diálogos viven en
`interfaz/ventanas.py` y las funciones puras y de estado en `interfaz/helpers.py`.

- **`__init__`** — idioma del perfil, estado visual, estilos, interfaz, cola y carga.
- **`_construir`** — encabezado con resumen y meta diaria, botones *Perfil* / menú `⋮`,
  acciones principales, buscador con chips, panel de filtros, barra contextual,
  tabla `Treeview` (con **Enfoque**) y pie con mensajes y auto-búsqueda.
- **`_crear_chip` / `_al_cambiar_chip` / `_actualizar_chips`** — chips con conteos,
  combinados con AND.
- **`_refrescar_opciones_filtros`** — reconstruye checkbuttons de fuente, zona, estado
  y enfoque conservando la selección.
- **`_leer_filtros`** — traduce chips y checkbuttons a los argumentos de `filtrar()`.
- **`pintar`** — repuebla la tabla conservando selección y scroll.
- **`al_seleccionar`** y **`_menu_contextual`** — barra contextual y clic derecho.
- **`_correr_hilo` / `_procesar_cola`** — Tk solo se toca desde el hilo principal:
  los hilos dejan resultados en la `cola` y `raiz.after` los drena.
- **`accion_buscar`** — lanza `comando_busqueda()` (main.py o `--buscar`) y muestra
  su salida en la barra de estado.
- **Búsqueda automática** — `alternar_auto` agenda `_auto_tick` cada
  `app_auto_minutos`; cada tic busca si no hay trabajo en curso y se reagenda.
- **`cerrar` / `_guardar_estado_ui`** — guarda geometría, orden y panel de filtros en
  `ui_state.json`.
- **`_activar_dpi`** — escalado nítido en Windows antes de crear `Tk`.
- **`main_entrada`** — `--version` imprime la versión; `--buscar` corre la búsqueda
  sin GUI (modo interno del ejecutable empaquetado); sin argumentos abre la ventana.

### Los diálogos (`VentanasMixin`, interfaz/ventanas.py)

- **`accion_perfil`** — tres pestañas (*Búsqueda*, *Compatibilidad* y *Enfoques*):
  zonas, términos, grupos de palabras, umbrales y anclas. Incluye **Importar CV**
  (texto, TXT/MD, DOCX, PDF) y **Exportar/Importar perfil**.
- **`accion_preferencias`** — auto-búsqueda, meta diaria, consultas por corrida,
  **idioma** (se aplica al reiniciar), avisos, abrir reporte y carpeta de datos.
- **`accion_estadisticas`** — total, estados, compatibilidad, enfoque, últimos 7 días
  y fuentes.
- **`accion_postulados` / `accion_guardar_ficha`** — historial de postulados con
  descripción y notas; guardado y descarga de descripciones.
- **`accion_negra`** — lista negra con vigencia y botón para restaurar.
- **`accion_bienvenida` / `accion_atajos`** — asistente del primer arranque y atajos.
- **`accion_actualizar`** — consulta GitHub, descarga en segundo plano y abre el
  instalador; los datos no se tocan.

### Helpers puros (`interfaz/helpers.py`)

- **`filtrar` / `ordenar` / `resumen_ofertas`** — filtros combinados, orden por
  columna y conteos.
- **`calcular_estadisticas`** — números de la ventana de estadísticas.
- **`proponer_palabras` / `fusionar_palabras`** — sugerencias desde el CV y fusión
  sin repetir.
- **`perfil_exportable` / `fusionar_perfil` / `guardar_perfil` / `leer_perfil`** —
  perfil compartible entre equipos (sin correo).
- **`leer_cv`** — texto de CV en TXT/MD, DOCX (stdlib) y PDF (`pypdf` o `pdftotext`).
- **`cargar_estado_ui` / `guardar_estado_ui`** y **`guardar_config_parcial`** —
  estado de la ventana y cambios puntuales de configuración.

## El puntaje de compatibilidad (`compatibilidad.py` + `puestos.py`)

- **Ancla obligatoria**: el TÍTULO debe contener una frase del área (`soporte`,
  `redes`, `network`, `help desk`, `NOC`, `infraestructura`, `data center`, `TI`...).
  Sin ancla, la oferta es Descartada aunque diga "software" o "sistemas".
- **Escala ponderada de 100**: ancla 40, evidencia fuerte 30 (máximo 2), media 20
  (máximo 2), contexto 10 (máximo 3) y castigo −15. Solo se puntúa el título: la
  ubicación decide la zona, no la naturaleza del puesto.
- **Regla de evidencia**: sin una coincidencia específica del área (más allá de las
  palabras genéricas) el máximo es **64 %**; con ancla, el mínimo es **40 %**. Así el
  umbral 65 separa "tiene evidencia del área" de "solo rol genérico".
- **Palabras genéricas**: `palabras_genericas` ("técnico", "analista", "sistemas"...)
  no prueban pertenencia al área y no cuentan como evidencia. Configurables por perfil.
- **Exclusiones ambiguas**: `palabras_excluidas_ambiguas` ("Customer Support") anulan
  solo si no hay evidencia independiente del área ("IT Customer Support" sí entra);
  la comprobación no se solapa con la propia frase excluida.
- **Naturaleza del puesto**: `palabras_excluidas` e `incompatibles` anulan la oferta.
  Los sectores que pueden acompañar a un puesto (`... y obra civil`) se toleran como
  *enfoque mixto* y bajan el puntaje; si el sector es el objeto, se descarta.
- **Categorías**: **Compatible** desde `compatibilidad_minima` (65), **Relacionada**
  desde `compatibilidad_relacionada` (40); debajo, Descartada.
- **Seniority**: `tope_senior` (activo por defecto) deja los puestos senior en
  Relacionada; se puede desactivar para perfiles que sí buscan seniority.
- **Familias**: `puestos.familia_de` etiqueta el título como Soporte, Redes,
  Infraestructura, Campo, Aplicaciones, Seguridad o General; la app la usa en la
  columna, el filtro y el reporte.
- **Coincidencia**: raíces con límite de palabra, sin acentos y un concepto cuenta
  una sola vez. Aho-Corasick hace una pasada O(n+m) y descarta al instante; el regex
  decide la coincidencia exacta.

## Idioma (`idioma.py`)

- Catálogos planos (`clave.tipo`) en `idioma/es.json` (base) e `idioma/en.json`.
- `t(clave, idioma, **valores)` busca en el idioma pedido, cae al español y luego a
  la propia clave; la interpolación tolera valores faltantes.
- La extracción es incremental: lo que no está en el catálogo permanece en español.

## Actualizaciones y empaquetado

- `actualizaciones.consultar_ultima()` lee la última release de GitHub;
  `elegir_asset()` escoge el paquete del sistema; `descargar()` verifica el SHA256 si
  existe; `aplicar()` ejecuta el instalador.
- `instalador.iss` instala el programa en Archivos de programa (con UAC) y nunca toca
  `%APPDATA%\BuscadorDePuestos`.
- `empaquetado/instalar.py` es el instalador portable de un solo uso: fusiona datos
  (paquete + copias viejas + datos vivos), instala, retira copias viejas con respaldo,
  crea accesos directos y desactiva la opción de instalación.
- En CI: `PyInstaller` genera el ejecutable por sistema, Inno Setup el instalador en
  Windows y, al empujar un tag `v*`, se publica la release.

## Pruebas y CI

- **Dónde**: `tests/` (291 pruebas). Redirigen rutas a temporales: **nunca tocan tus
  datos reales**.
- **Cómo**: `python -m unittest discover -s tests -v`.
- **CI**: ruff, compilación, pruebas y cobertura en Windows y Ubuntu con Python
  3.10/3.12/3.14; empaquetado en Windows/Ubuntu/macOS.

## Los archivos de datos (carpeta del usuario; ver `rutas.py`)

La carpeta se resuelve por sistema: `%APPDATA%\BuscadorDePuestos` en Windows,
`~/Library/Application Support/BuscadorDePuestos` en macOS y
`~/.local/share/buscador-de-puestos` (datos) + `~/.config/buscador-de-puestos`
(config) en Linux. `BUSCADOR_DATA` permite cambiarla. Los datos de versiones
anteriores en `buscador/data/` y `buscador/config.json` se migran la primera vez.

| Archivo | Contenido | Quién lo escribe |
|---|---|---|
| `ofertas.csv` | Filas: fecha;fuente;titulo;ubicacion;empresa;url;estado_envio | `main.py`, app |
| `lista_negra.json` | URLs que no deben volver a traerse | `pasar_a_lista_negra` |
| `vistas.json` | Qué URLs ya se vieron y cuándo | `main()` |
| `verificado.json` | Qué URLs se revisaron y cuándo | `verificar.py` |
| `reporte.html` | Visor de solo lectura | `escribir_reporte` |
| `historial.log` | Registro con fecha; rota al superar 1 MB | `registrar` |
| `ui_state.json` | Geometría, orden y panel de filtros | `app.py` |
| `postulados.json` | Fichas de puestos postulados: datos, descripción y notas | `postulados.py` |
| `.instalado.json` | Marca de la instalación de un solo uso | `empaquetado/instalar.py` |
| `.buscador.lock` | Bloqueo entre procesos | `bloqueo.py` |
| `backups/` | Copias de archivos, de migraciones entre versiones y de instalaciones | `almacen.py`, `main.py` |

## Si quieres cambiar algo, mira aquí

- **Otra zona o palabra** → botón *Perfil* (o `config.json`).
- **Más o menos consultas por corrida** → *Preferencias* o `config.json`.
- **Búsqueda automática** → casilla *Auto* del pie o *Preferencias*.
- **Meta diaria** → *Preferencias*.
- **Qué se guarda al postular** → menú ⋯ → *Postulados (historial)*.
- **Qué puestos entran** → pestaña *Enfoques*, *Palabras que descartan* y
  `palabras_genericas`; las anclas y la evidencia viven en el perfil.
- **Profundidad de Trabajo.org** → `max_paginas_trabajo_org`.
- **Cobertura de LinkedIn** → `linkedin_ubicaciones`, `max_paginas_por_busqueda`.
- **Otra fuente** → nuevo adaptador en `busqueda/adaptadores/` (hereda de `base.Adaptador`) + registrarlo en `adaptadores/__init__.py` y en `PRESUPUESTO_DEFECTO`.
- **Filtros de la búsqueda** → `pasa_filtros` en `main.py`; zona/remoto en `zonas.py`.
- **Filtros de la tabla** → `filtrar` y `ordenar` en `interfaz/helpers.py`; `_leer_filtros` en `app.py`.
- **Puntaje** → `compatibilidad.py`, `puestos.py` o *Perfil*.
- **Seniority** → `tope_senior` en `config.json` o *Perfil*.
- **Aspecto** → `COLORES` en `interfaz/helpers.py`; `_estilos` y `_construir` en `app.py`.
- **Un diálogo** → `interfaz/ventanas.py`.
- **Idioma** → `idioma/es.json` y `idioma/en.json`; se elige en *Preferencias*.
- **Actualizaciones** → `actualizaciones.py`, `instalador.iss` y el job de release en CI.
- **Cuándo se retira una oferta** → `estado_oferta` en `verificar.py`.
- **La seguridad de los datos** → `almacen.py`, `bloqueo.py`, `secretos.py` y `rutas.py`.
- **Cómo se prueba algo** → `tests/`; agrega un caso y corre la suite.
