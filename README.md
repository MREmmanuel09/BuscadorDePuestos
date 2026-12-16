# Buscador de Puestos

[![CI](https://github.com/MREmmanuel09/BuscadorDePuestos/actions/workflows/ci.yml/badge.svg)](https://github.com/MREmmanuel09/BuscadorDePuestos/actions/workflows/ci.yml)
[![Licencia: propietaria](https://img.shields.io/badge/licencia-propietaria-red.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)

<p align="center"><img src="docs/logo-128.png" alt="Buscador de Puestos" width="96"></p>

Herramienta de escritorio en Python (solo biblioteca estandar) que busca ofertas de
trabajo en **LinkedIn, Computrabajo, Trabajo.org, FindJob24h, elempleo y Tecoloco**,
las clasifica por
**enfoque real del puesto** (Soporte, Redes, Infraestructura, Campo, Aplicaciones,
Seguridad o General), les asigna un **puntaje de compatibilidad (0-100 %)** segun tu
perfil y te ayuda a postular todos los dias sin perder el seguimiento.

Por defecto incluye un perfil de soporte TI / redes, pero el motor es **general**: las
anclas, la evidencia del area, las palabras genericas y las exclusiones se editan
desde la app, asi que tambien sirve para otras areas (recursos humanos, atencion al
cliente, etc.). Consulta el [CHANGELOG](CHANGELOG.md) para ver los cambios de cada
version.

## Funciones

- **Aplicacion de escritorio** (Tkinter) con jerarquia clara: **Buscar ahora** y
  **Verificar** como acciones principales; el resto vive en el menu `⋮` o aparece
  solo al seleccionar ofertas.
- **Enfoque del puesto, no solo palabras**: una oferta debe tener un ancla real en el
  titulo (`soporte`, `redes`, `help desk`, `NOC`, `infraestructura`, `data center`...).
  Asi no entran "Senior Software Engineer", "Tecnologo de Alimentos" ni "Soporte de
  Aire Acondicionado" solo porque compartan una palabra.
- **Familias de puesto**: cada oferta se etiqueta como *Soporte*, *Redes*,
  *Infraestructura*, *Campo*, *Aplicaciones*, *Seguridad* o *General*. La tabla trae
  una columna **Enfoque** y el panel de filtros permite elegir una o varias.
- **Catalogo amplio con rotacion diaria**: 38 consultas (espanol e ingles); por
  defecto corre todas (`consultas_por_corrida: 0`), con 3 paginas por consulta.
  LinkedIn rota 2 de sus 5 ubicaciones por corrida (las cubre en 3 dias). Las 8
  esenciales siempre corren y el resto rota dia a dia si pones un limite en
  *Preferencias*.
- **Meta diaria de postulaciones**: el encabezado muestra `Hoy 2/5 postuladas` y
  *Preferencias* permite cambiar la meta. Se calcula con los eventos del historial.
- **Motor de busqueda v2 con 6 portales**: un planificador reparte consultas y
  ubicaciones con presupuesto por fuente; un ejecutor unico aplica 1 peticion/s por
  host, reintentos con espera exponencial, respeto de `Retry-After`, circuit breaker,
  cache condicional (ETag) y cursores persistentes. LinkedIn rota 2 ubicaciones por
  corrida (cubre las 5 en 3 dias) y no repite paginas sin novedades. Las fuentes
  corren en paralelo y una caida no detiene a las demas.
- **Progreso y cancelacion**: durante la busqueda la barra avanza por tarea y el
  boton **Cancelar** detiene la corrida en segundos, sin perder lo ya recogido.
- **Metricas por fuente**: peticiones, codigos HTTP, bytes, ofertas y errores quedan
  en `metricas/AAAA-MM-DD.jsonl`; `main.py --diagnostico` resume el plan y el estado,
  `--auditar` revisa el puntaje de ofertas guardadas y `--replay` reparsea HTML
  guardado sin red.
- **Filtros utiles**: busqueda con debounce, chips de *Afines* (Compatibles +
  Relacionadas, por defecto), *Compatibles*, *Relacionadas*, *Todas*, *Nuevas hoy*,
  *Sin postular* y *Remoto*, panel de filtros por fuente, zona, estado y enfoque, y
  encabezados ordenables.
- **Barra contextual**: al seleccionar ofertas aparecen *Marcar*, *Eliminar*,
  *Copiar enlace* y *Abrir*; no ocupan espacio cuando no hacen falta.
- **Menu de mantenimiento**: verificar disponibilidad, lista negra, postulados,
  depurar incompatibles, estadisticas, preferencias, atajos y **buscar
  actualizaciones**.
- **Puntaje de compatibilidad**: escala de 100 puntos sobre el **titulo** (ancla 40,
  evidencia fuerte 30, media 20, contexto 10 y castigo -15). **Compatible** (65 %+),
  **Relacionada** (40-64 %) o **Descartada** (no entra; se limpia desde el menu). Sin
  evidencia especifica del area el maximo es 64 %, asi que un "Tecnico en Sistemas"
  generico no compite con un "Soporte TI". Los puestos senior se muestran como
  Relacionadas (`tope_senior`, configurable). Umbrales editables.
- **Filtro inteligente**: zonas compartidas entre busqueda y tabla (con `pais` y
  `ubicaciones_excluidas` para no colar "San Jose, CA"), modo remoto, palabras que
  acepta/descarta, exclusiones por rubro y sectores mixtos: "Tecnico de Cableado
  Estructurado y Obra Civil" sigue siendo Redes, pero "Soporte para Aire
  Acondicionado" queda fuera.
- **Lista negra configurable**: lo que eliminas no vuelve a aparecer en ese plazo.
- **Deteccion de ofertas cerradas**: solo con evidencia positiva (fecha vencida,
  pagina 404/410, mensaje "ya no se aceptan solicitudes"...); un error de red
  **nunca** borra nada.
- **Datos protegidos**: escrituras atomicas, bloqueo entre la app y la tarea
  programada, backups rotativos y clave SMTP cifrada con DPAPI de Windows.
- **Datos portables**: perfil y ofertas viven en la carpeta del usuario, no en el
  repositorio; `BUSCADOR_DATA` permite una carpeta propia (USB). Incluye
  **exportar/importar perfil** entre equipos (nunca viaja la clave de correo).
- **Importar CV**: pega el texto o carga `.txt`/`.md`, `.docx` (con la biblioteca
  estandar) y `.pdf` (con `pypdf` opcional o el comando `pdftotext`). La app propone
  palabras para tu perfil y nada se agrega sin confirmar.
- **Fuentes resilientes**: reintentos con espera exponencial, circuit breaker por
  host y backoff especifico para 429/999: un sitio caido o que limita deja de recibir
  intentos en la misma corrida, sin detener a las demas fuentes.
- **Actualizaciones desde GitHub**: el menu `⋮` consulta las releases, descarga el
  paquete de tu sistema con verificacion de hash y abre el instalador. Los datos
  del usuario no se tocan.
- **Empaquetado**: ejecutable unico con PyInstaller e instalador de Windows con
  Inno Setup, generados por CI (incluye `pypdf` en el binario).
- **Busqueda automatica diaria** opcional con el Programador de tareas de Windows,
  notificaciones del sistema y reporte HTML de solo lectura (con columna de enfoque).

## Requisitos

- **Python 3.10+** de https://www.python.org/ (en Windows marca *Add python.exe to PATH*).
- Windows es la plataforma principal; en Linux y macOS se usan los lanzadores incluidos.
- Sin dependencias obligatorias: el nucleo corre con la biblioteca estandar.
- Opcional para PDF: `pip install ".[cv]"` (instala `pypdf`) o el comando `pdftotext`.

## Primeros pasos

1. Clona o descarga el repositorio.
2. Abre la aplicacion: **`Abrir Ofertas.cmd`** en Windows, **`abrir-ofertas.sh`** en
   Linux/macOS, o `python "Abrir Buscador de Puestos.py"` en cualquier sistema.
3. En el primer arranque aparece el asistente: define zonas, remoto y, si quieres,
   pega tu CV para que proponga palabras. Tambien puedes pulsar **Editar perfil**.
4. Pulsa **Buscar ahora**.
5. En **Preferencias** ajusta la **meta diaria**, las **consultas por corrida** y el
   **idioma**.

### Como sacar mas opciones cada dia

- **Sube las consultas por corrida**: por defecto ya corre todas (`0`); si lo bajas,
  subelo a 20-24 o pon `0`. Tardara mas, pero cubre mas vocabulario y fuentes.
- **Revisa la pestana Enfoques**: si un puesto que si te interesa queda fuera, agrega
  su palabra al ancla (por ejemplo `noc`, `field service`, `soporte de aplicaciones`).
  Si queda como Relacionada, agrega la frase exacta a `palabras_fuertes` (por ejemplo
  `soc engineer`, `domain support`).
- **Ajusta las palabras que descartan**: si quieres volver a ver algun rubro, quita
  la frase.
- **Amplia zonas solo si el transporte lo permite**: agregar Heredia o distritos del
  GAM destraba muchas ofertas de LinkedIn; el sistema no lo hace por ti.
- **Corre la busqueda a diario**: la rotacion de consultas esta pensada para que en
  una semana se cubra todo el catalogo sin repetir siempre lo mismo.
- **Postula desde Compatibles y luego Relacionadas**: la columna **Enfoque** y el
  filtro del mismo nombre te dejan armar una lista corta por tipo de puesto.

## Datos: donde viven y como se conservan

En el primer arranque se crea `config.json` a partir de `config.example.json` en la
**carpeta del usuario**:

| Sistema | Datos |
|---|---|
| Windows | `%APPDATA%\BuscadorDePuestos` |
| Linux | `~/.local/share/buscador-de-puestos` (datos) + `~/.config/buscador-de-puestos` (config) |
| macOS | `~/Library/Application Support/BuscadorDePuestos` |

La variable `BUSCADOR_DATA` permite usar otra carpeta (modo portable/USB). Los datos
de versiones anteriores que estaban en `buscador/data/` o `buscador/config.json` se
migran solos la primera vez, conservando el original.

La interfaz esta en espanol por defecto: `idioma` es `"es"` y `"en"` activa el ingles
beta; se cambia en *Preferencias* (se aplica al reiniciar).

## Actualizar sin perder datos

- **Actualizador integrado**: menu `⋮` → *Buscar actualizaciones*. La app consulta las
  releases del repositorio en GitHub, elige el paquete de tu sistema, lo descarga
  verificando su hash y lo aplica. En Windows abre el instalador de Inno Setup (se
  actualiza en su sitio). En Linux instala el binario nuevo, actualiza el lanzador,
  retira la copia vieja, respalda una generación y relanza la app; si el binario no
  arranca, restaura lo anterior.
- **Instalador de Windows** (Inno Setup): instala en
  `Archivos de programa\BuscadorDePuestos` (pide permiso de administrador) con accesos directos y desinstalador;
  **no toca** `%APPDATA%\BuscadorDePuestos`, donde viven tus ofertas y tu perfil.
- **Migraciones automaticas**: al arrancar, si el formato de datos es viejo se migra
  solo (config, CSV de ofertas y lista negra). Antes de migrar se guarda una copia
  completa en `backups/migracion-v<version>-<fecha>/` (se conservan las 3 ultimas).
- **Proteccion contra versiones futuras**: si los datos los escribio una version mas
  nueva de la app, esta no los sobrescribe: avisa y pide actualizar.
- **Otros equipos**: en *Perfil* usa **Exportar perfil** / **Importar perfil**. El
  archivo lleva zonas, terminos, palabras y umbrales; nunca la clave de correo. Cada
  equipo conserva sus propias ofertas y su lista negra.
- **No compartas la misma carpeta en vivo** por red o nube entre varios equipos: el
  bloqueo funciona en disco local y los archivos sincronizados pueden corromperse.
- **Version instalada**: `python buscador/app.py --version`.

## Capturas

**Aplicacion principal** - chips de filtro, encabezados ordenables, barra contextual
al seleccionar una oferta y el detalle de fuente/antiguedad en el pie (datos ficticios):

![Aplicacion principal con ofertas de ejemplo](docs/app-principal.png)

**Editar perfil** - pestanas *Busqueda*, *Compatibilidad* y *Enfoques*:

![Ventana Editar perfil](docs/app-perfil.png)

## Estructura

```
buscador/
  app.py             # ventana principal y punto de entrada (GUI y --buscar)
  interfaz/          # helpers puros y ventanas secundarias (VentanasMixin)
  idioma.py          # carga de catalogos y traduccion de textos
  idioma/            # catalogos: es.json (base) y en.json (ingles beta)
  actualizaciones.py # consulta GitHub Releases, descarga con hash y abre el instalador
  main.py            # busqueda, filtros, lista negra, meta diaria, reporte
  compatibilidad.py  # puntaje ponderado 0-100 %, evidencia y categoria
  puestos.py         # ancla del perfil, familia (Soporte.../General) y naturaleza
  zonas.py           # regla unica de zona, pais y remoto (busqueda + tabla)
  texto.py           # utilidades de texto compartidas (acentos, patrones, URLs)
  rutas.py           # carpetas de datos/config del usuario y migracion
  postulados.py      # fichas de puestos postulados (descripcion y notas)
  verificar.py       # deteccion de ofertas cerradas (evidencia positiva)
  eliminar.py        # borrado por terminal (avanzado)
  almacen.py         # escrituras atomicas, backups y lectura segura
  bloqueo.py         # bloqueo entre procesos
  secretos.py        # cifrado DPAPI de la clave SMTP
  version.py         # version de la aplicacion
  config.example.json# plantilla de configuracion (versionada)
  busqueda/          # motor v2: planificador, ejecutor, HTTP, estado, metricas, informe
  busqueda/adaptadores/ # linkedin, computrabajo, trabajo_org, findjob24h, elempleo, tecoloco
  data/              # datos de versiones anteriores (se migran a la carpeta del usuario)
empaquetado/instalar.py # instalador de un solo uso (paquete portable)
instalador.iss       # instalador de Windows (Inno Setup)
buscador.spec        # receta de PyInstaller
docs/                # capturas de la aplicacion y logo (PNG/SVG)
tests/               # pruebas unitarias (unittest)
.github/workflows/   # integracion continua (CI)
pyproject.toml       # metadatos y herramientas de desarrollo
```

Todo el codigo esta documentado en espanol (docstring en cada funcion) y la guia
completa de como funciona esta en **[MAPA_DEL_CODIGO.md](MAPA_DEL_CODIGO.md)**.

## Empaquetar e instalar

Para repartir la app sin que el usuario instale Python:

```
python -m pip install ".[cv]" "pyinstaller>=6"
python -m PyInstaller --noconfirm buscador.spec
```

El resultado queda en `dist/` (`BuscadorDePuestos.exe` en Windows,
`BuscadorDePuestos` en Linux/macOS) e incluye la lectura de PDF si `pypdf` estaba
instalado al construir. En Windows, con Inno Setup 6, se genera ademas el instalador:

```
iscc /DVersion=2.0.0 instalador.iss
```

El CI construye los tres sistemas y, al empujar un tag `v*`, publica la release con
los artefactos. Esa release es la que consume el actualizador de la app.

## Pruebas y CI

- **Como**: desde la raiz, `python -m unittest discover -s tests -v`.
- **Que cubre** (291 pruebas): filtros, config y migraciones, lista negra, verificador
  de ofertas, helpers de la interfaz, motor de busqueda v2 (planificador, ejecutor,
  HTTP, cache, estado, metricas, normalizacion y dedup), adaptadores de los 6
  portales con fixtures, integracion con servidor HTTP local, motor Aho-Corasick,
  bloqueo, DPAPI, idioma, actualizador e instalador; hay una prueba de humo de la
  GUI que se omite cuando no hay pantalla.
- **Aislamiento**: todas las pruebas redirigen rutas a temporales; nunca tocan tus
  datos reales.
- **CI**: `.github/workflows/ci.yml` pasa `ruff`, compila y corre las pruebas con
  cobertura en Windows y Ubuntu con Python 3.10, 3.12 y 3.14; ademas empaqueta en los
  tres sistemas.

## Aviso

Uso personal: las fuentes se consultan publicamente con pausas entre solicitudes y
pueden cambiar sin aviso. Respeta los terminos de uso de cada sitio.

## Licencia

Software **propietario**: Copyright (c) 2026 Emmanuel Pérez Mora. Todos los
derechos reservados. El uso se rige por el [EULA](EULA.txt) y los componentes de
terceros por sus propias licencias ([THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt)).
