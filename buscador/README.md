# Buscador de Puestos

Modulo de escritorio que busca ofertas en Costa Rica, las clasifica por **enfoque real
del puesto**, les asigna un **puntaje de compatibilidad** segun tu perfil y te ayuda a
postular todos los dias sin perder el seguimiento. El motor es **general**: el perfil
de ejemplo es soporte TI / redes, pero puedes cargar cualquier area (recursos humanos,
atencion al cliente, etc.) cambiando sus listas.

## Uso diario (aplicacion)

- **`Abrir Ofertas.cmd`** (Windows), **`abrir-ofertas.sh`** (Linux/macOS) o
  `python "Abrir Buscador de Puestos.py"` abre la interfaz.
- **Filtros rapidos**: chips de *Afines* (Compatibles + Relacionadas, por defecto),
  *Compatibles*, *Relacionadas*, *Todas*, *Nuevas hoy*, *Sin postular* y *Remoto*; el
  boton *Filtros* abre fuente, zona, estado y **enfoque**.
  Los filtros activos se ven en una linea de resumen y *Limpiar* los restablece.
- **Orden por columna**: clic en *Puesto*, *Empresa*, *Enfoque*, *Compat*, *Ubicacion*,
  *Dias* o *Estado*; la flecha indica el sentido.
- **Seleccion contextual**: al marcar filas aparecen *Marcar*, *Eliminar*, *Copiar
  enlace* y *Abrir*. El menu contextual (clic derecho) ofrece lo mismo.
- **Menu `⋮`**: verificar, lista negra, postulados, depurar incompatibles, estadisticas,
  preferencias, atajos y **buscar actualizaciones**.
- Cada oferta muestra su **% de compatibilidad** y su **enfoque**; la fuente y la
  antiguedad aparecen en el pie al seleccionarla.
- El encabezado muestra la **meta diaria**: `Hoy 3/5 postuladas`.
- Doble clic o `Enter` abre la oferta en el navegador.
- `buscar.cmd` solo ejecuta la busqueda sin abrir la app.

## Que hace cada ejecucion

1. Consulta 6 fuentes publicas en paralelo: LinkedIn, Computrabajo, Trabajo.org,
   FindJob24h, elempleo y Tecoloco. Si una falla, las demas siguen. Por defecto usa
   el catalogo completo (`consultas_por_corrida: 0`), con presupuesto por fuente y
   cursores persistentes; si pones un limite, las 8 esenciales siempre corren y el
   resto rota dia a dia (`busqueda/planificador.py`). LinkedIn rota 2 ubicaciones
   por corrida y las cubre todas en 3 dias.
2. **Exige un ancla del perfil en el titulo** y descarta otros rubros/roles. Luego
   **puntua (0-100 %)** contra tu perfil: ancla 40, fuerte 30, media 20, contexto 10 y
   castigo -15. **Compatible** (65 %+), **Relacionada** (40-64 %) o **Descartada** (no
   entra). Sin evidencia especifica del area el maximo es 64 %; los puestos senior se
   quedan en Relacionada si `tope_senior` esta activo.
3. Etiqueta cada oferta con su **enfoque** (Soporte, Redes, Infraestructura, Campo,
   Aplicaciones, Seguridad o General).
4. Descarta repetidas por URL o por (titulo, empresa, ubicacion), dando prioridad a
   LinkedIn y completando campos faltantes; tambien descarta las ya vistas
   (`vistas.json`), las de lista negra (`lista_negra.json`) y las vacantes temporales
   con fecha vencida en el titulo.
5. Borra automaticamente las ofertas con mas de `dias_retencion` dias (30 por defecto;
   las marcadas con `estado_envio` se conservan) y las mueve a la lista negra.
6. Agrega las nuevas a `ofertas.csv` (separador `;`, se abre con Excel).
7. **Verifica si siguen disponibles**: si la pagina dice "ya no se aceptan
   solicitudes", responde 404/410, perdio su ID o su `validthrough` vencio, la retira
   y la pone en lista negra. Solo con evidencia positiva; un error de red nunca borra.
8. Genera `reporte.html` (solo lectura, con columnas Compat y Enfoque).
9. Avisa con una notificacion del sistema y registra el embudo en `historial.log`.

## Configuracion

En el primer arranque se crea `config.json` a partir de `config.example.json` en la
carpeta del usuario (en Windows, `%APPDATA%\BuscadorDePuestos`; en Linux,
`~/.config/buscador-de-puestos`; en macOS, `~/Library/Application Support/BuscadorDePuestos`).
La variable `BUSCADOR_DATA` permite usar otra carpeta y los datos viejos de
`buscador\data\` o `buscador\config.json` se migran solos la primera vez. Lo mas comun
es editar el perfil desde la aplicacion; las claves manuales son:

- `palabras_clave_busqueda`: terminos que se consultan en las fuentes (catalogo de 38; por defecto corre todos).
- `consultas_fijas`: cuantas de esas consultas corren siempre (defecto 8).
- `consultas_por_corrida`: cuantas consultas usa cada fuente por corrida (defecto 0 = todas).
- `anclas_puesto`: frases que debe contener el titulo para que la oferta sea del perfil.
- `palabras_fuertes`: evidencia fuerte del area (30 puntos; maximo 2).
- `palabras_clave`: evidencia media (20 puntos; maximo 2).
- `palabras_contexto`: tecnologias y herramientas (10 puntos; maximo 3).
- `palabras_castigo`: restan 15 puntos (idiomas avanzados, seniority...).
- `palabras_excluidas`: otros roles o rubros que anulan la oferta.
- `palabras_excluidas_ambiguas`: frases que anulan solo si no hay evidencia del area
  independiente de la propia frase ("Customer Support" si, "IT Customer Support" no).
- `incompatibles`: rubros ajenos; un sector de contexto ("... y obra civil") se tolera
  como enfoque mixto, pero si es el objeto ("soporte para aire acondicionado") anula.
- `palabras_genericas`: roles que no prueban area ("tecnico", "analista", "sistemas");
  sin evidencia especifica el maximo es 64 %.
- `compatibilidad_minima`: % desde el que una oferta es **Compatible** (defecto 65).
- `compatibilidad_relacionada`: % desde el que es **Relacionada** (defecto 40).
- `meta_puntos`: clave heredada; la escala nueva es fija de 100 puntos.
- `palabras_remoto`: palabras que marcan una oferta como remota.
- `zonas`: zonas aceptadas (tambien se usan para las paginas de Trabajo.org).
- `pais`: pais del perfil (defecto `Costa Rica`); se acepta solo si la ubicacion no
  trae otra ciudad o provincia.
- `ubicaciones_excluidas`: paises/estados que nunca entran (evita "San Jose, CA").
- `tope_senior`: si es `true`, los puestos senior se quedan en Relacionada.
- `incluir_remoto`: acepta teletrabajo sin importar la zona.
- `dias_retencion`: dias antes de que una oferta se borre sola (defecto 30).
- `dias_lista_negra`: dias que una oferta eliminada no puede volver a aparecer (defecto 15).
- `verificar_en_busqueda`: activa la deteccion de ofertas cerradas en cada corrida.
- `verificar_max_por_corrida`: cuantas ofertas viejas se revisan por corrida (defecto 30).
- `max_paginas_por_busqueda`: paginas por consulta en Computrabajo/LinkedIn/FindJob24h (defecto 3).
- `max_paginas_trabajo_org`: paginas por zona en Trabajo.org (defecto 8).
- `linkedin_ubicaciones`: ubicaciones que recorre LinkedIn (defecto 5).
- `meta_postulaciones_dia`: meta diaria del encabezado (defecto 5; `0` = sin meta).
- `pausa_segundos`: espera entre solicitudes (defecto 0.7).
- `notificar_toast`, `abrir_reporte`, `app_auto_minutos`: avisos y automatizacion.
- `idioma`: `"es"` (defecto) o `"en"` (ingles beta); se aplica al reiniciar.
- `correo`: para el aviso por email, activar y llenar con una clave de aplicacion de
  Gmail. La clave se cifra con DPAPI en `clave_app_cifrada` al guardar.
- `sectores_mezclables`: lista opcional de sectores que pueden acompañar al puesto;
  si falta, el motor usa su lista interna.
- `config_version`: version del formato (4); la app migra datos viejos con respaldo.

## Aplicacion

- **Buscar ahora**: corre la busqueda completa y actualiza la tabla.
- **Verificar**: revisa las ofertas viejas y retira las que ya no existen.
- **Perfil**: zonas, terminos, grupos de palabras, umbrales y anclas; incluye
  **Importar CV** (texto, TXT/MD, DOCX y PDF) y **Exportar/Importar perfil**.
- **Preferencias**: auto-busqueda, meta diaria, consultas por corrida, idioma, avisos,
  abrir reporte y carpeta de datos.
- **Postulados (historial)**: fichas de los puestos marcados, con descripcion
  descargada y notas para la entrevista.
- **Lista negra**: lo oculto, su fecha de expiracion y boton para restaurar.
- **Depurar**: retira las ofertas Descartadas (bajo el umbral) a la lista negra.
- **Estadisticas**: total, estados, compatibilidad, enfoque, ultimos 7 dias y fuentes.
- **Buscar actualizaciones**: consulta GitHub, descarga el paquete del sistema y abre
  el instalador.

## Datos y seguridad

- **Ubicacion**: datos y `config.json` en la carpeta del usuario (`rutas.py`);
  `BUSCADOR_DATA` permite otra carpeta. Las versiones anteriores se migran solas.
- Cada escritura usa un archivo temporal y `os.replace`: un cierre inesperado no deja
  el CSV o los JSON a medias.
- `.buscador.lock` evita que dos procesos escriban a la vez.
- Antes de purgar, eliminar o migrar se guarda una copia en `backups/`.
- La clave SMTP se cifra con DPAPI de Windows; en POSIX el config queda con permisos
  `0600`.
- `ui_state.json` guarda tamano de ventana, orden y panel de filtros.

## Pruebas y CI

- `python -m unittest discover -s tests -v` desde la raiz (carpeta `tests/`).
- **291 pruebas**; todo usa temporales: nunca toca tus datos reales.
- El CI (`.github/workflows/ci.yml`) pasa `ruff`, compila y corre las pruebas con
  cobertura en Windows y Ubuntu (3.10/3.12/3.14); tambien empaqueta en los tres
  sistemas y publica la release al empujar un tag `v*`.

## Borrar ofertas (evitar cola infinita)

- **Manual (app):** seleccionar y *Eliminar* → lista negra por `dias_lista_negra`.
- **Depurar (app):** retira todas las Descartadas de una vez.
- **Automatico:** cada corrida purga las de mas de `dias_retencion` dias.
- **Cerradas:** el verificador retira las finalizadas.
- **Terminal:** `python buscador/eliminar.py` o `python buscador/verificar.py`.

## Empaquetado e instalacion

- Ejecutable: `python -m PyInstaller --noconfirm buscador.spec`.
- Instalador de Windows: `iscc /DVersion=2.0.0 instalador.iss`.
- Paquete portable de un solo uso: `empaquetado/instalar.py` (fusiona datos,
  instala, retira copias viejas con respaldo y desactiva la opcion de instalacion).
- Tras instalar, las actualizaciones se piden desde la app (GitHub Releases).

## Limitaciones conocidas

- Algunos portales (ej. Gente Coyol) requieren inicio de sesion: revisarlos a mano.
- LinkedIn se consulta por su endpoint publico de invitados; puede cambiar o
  bloquearse sin aviso. La app espera cada vez mas ante 429/999 y corta la fuente tras
  varios bloqueos seguidos. Respaldo: alertas de empleo por correo.
- Trabajo.org puede responder 403 temporalmente; en ese caso esa fuente devuelve 0 y
  las demas siguen. No se reintenta agresivamente para no empeorar el bloqueo.
- Las zonas se amplian desde **Editar perfil**.
- Uso personal: las fuentes son publicas y se consultan con pausas.
