"""Motor de compatibilidad: puntua cada oferta contra el perfil configurado.

Funciones puras (sin red ni archivos): reciben la oferta y el diccionario de
configuracion, y devuelven el porcentaje y la categoria (Compatible,
Relacionada o Descartada).

El motor es **general**: no conoce ningun area (TI, RRHH, call center...).
Todo el conocimiento del area vive en las listas del perfil:

- `anclas_puesto`: palabras que prueban que el puesto es del area.
- `palabras_fuertes` / `palabras_clave` / `palabras_contexto`: evidencia en
  tres niveles de peso.
- `palabras_genericas`: sustantivos de rol que sirven para cualquier area
  ("tecnico", "analista", "ingeniero", "operador"...). Por si solos no prueban
  nada: si todo lo que coincide es generico, el puntaje se limita a
  `TOPE_SIN_EVIDENCIA` (Relacionada).
- `palabras_excluidas`: otros rubros o roles que anulan la oferta.
- `palabras_excluidas_ambiguas`: frases que solo anulan si NO hay evidencia
  independiente del area ("customer support" anula, pero "IT Customer
  Support" no porque "IT" es evidencia aparte).
- `incompatibles`: rubros ajenos; un sector de contexto (industrial,
  automotriz, salud...) solo se tolera si aparece como añadido y hay
  evidencia del area ("Soporte TI en planta automotriz" si, "Tecnico en
  Sistemas Automotrices" no).

Escala de 100 puntos: ancla 40, fuerte 30 (max 2), media 20 (max 2),
contexto 10 (max 3) y castigo -15. Con ancla el minimo es 40 (Relacionada);
sin evidencia especifica el maximo es 64.

Las palabras son raices con limite de palabra: "informatic" coincide con
"informatica" y "soporte tecnico" con "Soporte Tecnico", pero "n1" no
coincide dentro de otra palabra.
"""
import functools
import re

from compatibility_engine import AhoCorasickEngine
from puestos import FAMILIA_NINGUNA, clasificar
from texto import compilar, sin_acentos

CATEGORIA_COMPATIBLE = "Compatible"
CATEGORIA_RELACIONADA = "Relacionada"
CATEGORIA_DESCARTADA = "Descartada"

PESO_ANCLA = 40
PESO_FUERTE = 30
PESO_MEDIA = 20
PESO_CONTEXTO = 10
PESO_CASTIGO = -15
MAX_FUERTES = 2
MAX_MEDIAS = 2
MAX_CONTEXTO = 3

# Sin ninguna coincidencia especifica (todo generico) no se pasa de aqui:
# queda como Relacionada aunque el titulo sume varios roles genericos.
TOPE_SIN_EVIDENCIA = 64
# Con ancla, la oferta nunca baja de Relacionada (salvo exclusion).
PISO_CON_ANCLA = 40

# Genericas: sustantivos de rol que existen en cualquier area. Se pueden
# reemplazar desde el perfil con la clave `palabras_genericas`.
GENERICAS_DEFECTO = [
    "tecnico", "technician", "analista", "analyst", "operador", "operator",
    "especialista", "specialist", "ingeniero", "engineer", "administrador",
    "administrator", "asistente", "assistant", "coordinador", "coordinator",
    "manager", "gerente", "supervisor", "jefe", "jefa", "lider", "leader",
    "agente", "agent", "auxiliar", "encargado", "consultor", "consultant",
    "asociado", "associate", "practicante", "pasante", "aprendiz", "trainee",
    "sistemas", "system", "systems", "servicios", "services", "area",
    "departamento", "department",
]

FUERTES_DEFECTO = [
    "soporte ti", "soporte tecnico", "soporte al usuario", "soporte de ti",
    "tecnico informatico", "help desk", "helpdesk", "service desk",
    "mesa de ayuda", "technical support", "it support", "soporte en sitio",
    "support engineer", "support analyst", "support specialist",
    "support technician", "desktop support", "desktop technician",
    "it technician", "network technician", "network engineer",
    "network administrator", "network operations", "noc", "noc analyst",
    "soc analyst", "redes", "network", "networking", "sysadmin",
    "administrador de red", "administrador de redes",
    "administrador de sistemas", "ciberseguridad", "cybersecurity",
    "data center", "datacenter", "application support", "product support",
    "service now", "servicenow", "field service", "field technician",
    "tecnico de redes", "tecnico de soporte", "tecnico de sistemas",
    "operador de sistemas",
    "planta externa", "soportista", "cableado estructurado", "fibra optica",
    "soporte n1", "soporte n2", "soporte nivel 1", "soporte nivel 2",
    "microsoft 365", "m365", "office 365", "active directory", "windows server",
    "microsoft teams", "intune", "entra", "exchange", "sharepoint",
]

MEDIAS_DEFECTO = [
    "soporte", "support", "sistemas", "infraestructura", "telecom",
    "telecomunicacion", "servidor", "cableado", "informatic",
    "information technology", "software", "base de datos", "dba",
    "aplicaciones", "applications", "ti", "it",
]

CONTEXTO_DEFECTO = [
    "windows", "m365", "office 365", "microsoft teams", "teams",
    "active directory", "endpoint", "n1", "nivel 1", "l1", "n2", "nivel 2",
    "l2", "wifi", "wireless", "desktop", "firewall", "vlan", "dhcp",
    "dns", "vpn", "ipv4", "ipv6", "enrutamiento", "routing", "switching",
    "switch", "router", "cisco", "ccna", "ccst", "juniper", "fortinet",
    "hardware", "impresora", "linux", "ubuntu", "docker", "kubernetes",
    "vmware", "virtualizacion", "powershell", "python", "git", "azure",
    "aws", "cloud", "sql", "tecnico", "technician", "analista", "analyst",
    "especialista", "specialist", "ingeniero", "engineer", "administrador",
    "administrator", "operador", "operator", "access point", "monitoreo",
    "tickets", "cctv", "videovigilancia", "ti", "it",
]

CASTIGO_DEFECTO = [
    "bilingual", "bilingue", "fluent english", "ingles avanzado",
    "advanced english", "english advanced", "english b2", "english c1",
    "ingles b2", "ingles c1", "french", "frances", "portugues", "german",
    "aleman", "italian", "italiano", "mandarin", "trilingue", "senior",
    "sr", "lead", "principal",
]

EXCLUIDAS_DEFECTO = [
    "redes sociales", "community manager", "marketing", "publicidad",
    "calidad", "vendedor", "ventas", "comercial", "contabilidad",
    "recursos humanos", "rrhh", "abogad", "juridic", "legal", "contador",
    "secretari", "recepcionista", "sales representative", "sales manager",
    "sales support", "account executive", "business development",
    "software engineer", "software developer", "full stack", "frontend",
    "backend", "desarrollador", "programador", "developer",
    "data scientist", "machine learning", "qa engineer", "qa analyst",
    "quality assurance", "tester", "french", "frances", "portugues",
    "german", "aleman", "italian", "italiano", "mandarin", "chino",
    "trilingue", "business support", "quality", "p2p helpdesk",
    "account manager", "sales engineer", "title & registration",
]

# Frases de rol ambiguas: anulan solo si el titulo no trae evidencia del
# area aparte de la propia frase. "Customer Support" se descarta, pero
# "IT Customer Support" entra porque "IT" es evidencia independiente.
EXCLUIDAS_AMBIGUAS_DEFECTO = [
    "customer support", "customer service", "servicio al cliente",
    "atencion al cliente", "call center", "telemarketing",
    "soporte a clientes", "client support representative",
    "client support agent", "banking support representative",
    "multichannel banking support", "people support", "employee support",
    "hr support", "talent support", "operations support agent",
    "customer engagement", "business support",
]

INCOMPATIBLES_DEFECTO = [
    "aire acondicionado", "acondicionad", "hvac", "refrigeracion",
    "climatizacion", "plomeria", "fontaneria", "electricista",
    "electricidad", "soldadura", "mecanica automotriz", "mecanic",
    "mecatron", "electromecanic", "automotr", "civil", "construccion",
    "constructiv", "alimentos", "nutricion", "ortoped", "orthoped",
    "odontolog", "dental", "enfermer", "farmac", "veterinari", "paciente",
    "laboratorista", "quirofan", "maquinaria", "equipos medicos",
    "biomedic", "electromedicina", "plc", "scada", "robotica", "industrial",
    "operational technology", "sistemas de agua",
]

# Sectores que pueden aparecer como añadido en un puesto del area sin
# anularlo: "Tecnico de Cableado Estructurado y Obra Civil" sigue siendo
# redes. Si el sector es el objeto del puesto ("Soporte para Aire
# Acondicionado") se descarta igual. Se puede reemplazar desde el perfil
# con la clave `sectores_mezclables`.
SECTORES_MEZCLABLES = (
    "civil", "construccion", "electromecanic", "mecanic", "electricidad",
    "soldadura", "hvac", "refrigeracion", "aire acondicionado",
    "acondicionad", "plomeria", "alimentos", "nutricion", "paciente",
    "farmac", "odontolog", "dental", "enfermer", "veterinari", "ortoped",
    "orthoped", "laboratorista", "quirofan", "maquinaria", "equipos medicos",
    "biomedic", "electromedicina", "plc", "scada", "robotica", "industrial",
    "automotr", "mecatron",
)

COMPATIBILIDAD_MINIMA_DEFECTO = 65
COMPATIBILIDAD_RELACIONADA_DEFECTO = 40
META_PUNTOS_DEFECTO = 4  # legado: la escala nueva es fija de 100

# Los puestos senior se muestran como Relacionadas aunque el titulo sume mucho:
# siguen siendo una opcion, pero no compiten con las vacantes junior/mid.
# `tope_senior` permite desactivarlo en perfiles donde la jefatura es el
# objetivo (por ejemplo RRHH).
SENIORIDAD = (
    "senior", "sr", "lead", "principal", "staff", "manager", "gerente",
    "jefe", "supervisor", "coordinador", "lider", "l3", "n3", "nivel 3",
)
JUNIOR = ("junior", "jr", "trainee", "practicante", "intern", "pasant")


def _normalizar(lista):
    """Convierte una lista de palabras del config en tupla sin acentos ni vacios."""
    return tuple(sin_acentos(str(p)).strip() for p in lista if str(p).strip())


def _grupo(cfg, clave, defecto):
    """Lista normalizada del config; los defectos se usan solo si la clave falta."""
    return _normalizar(cfg[clave] if clave in cfg else defecto)


def _listas(cfg):
    """Extrae y normaliza los grupos de palabras del config (con valores por defecto)."""
    return {
        "fuertes": _grupo(cfg, "palabras_fuertes", FUERTES_DEFECTO),
        "medias": _grupo(cfg, "palabras_clave", MEDIAS_DEFECTO),
        "contexto": _grupo(cfg, "palabras_contexto", CONTEXTO_DEFECTO),
        "castigo": _grupo(cfg, "palabras_castigo", CASTIGO_DEFECTO),
        "excluidas": _grupo(cfg, "palabras_excluidas", EXCLUIDAS_DEFECTO),
        "ambiguas": _grupo(
            cfg, "palabras_excluidas_ambiguas", EXCLUIDAS_AMBIGUAS_DEFECTO
        ),
        "incompatibles": _grupo(cfg, "incompatibles", INCOMPATIBLES_DEFECTO),
        "genericas": _grupo(cfg, "palabras_genericas", GENERICAS_DEFECTO),
    }


@functools.lru_cache(maxsize=128)
def _motor(palabras):
    """Automata Aho-Corasick de un grupo de palabras (se construye una vez).

    'palabras' debe ser tupla (lo normaliza _grupo/_normalizar); el cache
    evita reconstruir el automata en cada oferta puntuada.
    """
    return AhoCorasickEngine([(p, "candidatos") for p in palabras])


def _coinciden(texto, palabras):
    """Devuelve las palabras (normalizadas) cuyos patrones aparecen en el texto.

    Prefiltro Aho-Corasick: una sola pasada O(n+m) sobre el titulo decide si
    hay algun candidato; si no lo hay, los N regex no pueden coincidir tampoco
    y se saltan (caso comun al descartar un puesto). Si hay candidato, el
    regex decide para conservar exactamente la semantica de palabra con
    limite ("n1" no coincide dentro de "Fun1dad", "sr" no dentro de "sra").
    """
    if not palabras:
        return []
    candidatos = _motor(tuple(palabras)).search(str(texto)).get("candidatos")
    if not candidatos:
        return []
    return [p for p, patron in zip(palabras, compilar(palabras)) if patron.search(texto)]


def _unicos(palabras):
    """Quita de un grupo las palabras contenidas en otra mas larga ya presente.

    Evita contar dos veces el mismo concepto: "telecom" con "telecomunicacion"
    o "civil" con "obra civil".
    """
    return [
        p for p in palabras
        if not any(p != q and len(q) > len(p) and p in q for q in palabras)
    ]


def _sin_repetir(menores, mayores):
    """Quita de 'menores' lo que ya conto en un grupo de mayor peso."""
    return [p for p in menores if not any(p in m for m in mayores)]


def _generica(palabra, genericas):
    """Indica si una palabra o frase es solo un rol generico.

    Una frase cuenta como generica si todas sus palabras con contenido estan
    en la lista: "tecnico en sistemas" si, "tecnico de soporte" no porque
    "soporte" no es generico.
    """
    if not genericas:
        return False
    if palabra in genericas:
        return True
    partes = [p for p in palabra.split() if len(p) > 2]
    if not partes:
        return False

    def conocida(parte):
        """Indica si la parte coincide con una generica por raiz."""
        return any(
            parte == g or parte.startswith(g) or g.startswith(parte)
            for g in genericas
        )

    return all(conocida(parte) for parte in partes)


def _sector_mezclable(palabra, cfg=None):
    """Indica si la palabra descartada es un sector que puede ir como añadido."""
    sectores = _normalizar(
        (cfg or {}).get("sectores_mezclables") or SECTORES_MEZCLABLES
    )
    return any(
        palabra == sector or palabra in sector or sector in palabra
        for sector in sectores
    )


def _es_mixto(texto, palabra, fuertes):
    """Decide si un sector ajeno acompaña al puesto en vez de definirlo.

    Se tolera solo cuando hay una frase fuerte del area y el sector aparece
    como añadido ("... y obra civil", "... , area industrial"). Si el sector
    es el objeto ("soporte para aire acondicionado", "tecnico en
    refrigeracion") no se tolera y la oferta se descarta.
    """
    patron = compilar((palabra,))[0]
    coincidencia = patron.search(texto)
    if not coincidencia:
        return False
    antes = texto[: coincidencia.start()]
    if re.search(r"\b(?:para|en)\s+(?:\w+\s+){0,3}$", antes):
        return False
    if not re.search(r"(?:\by\b|\be\b|,)\s+(?:\w+\s+){0,3}$", antes):
        return False
    return bool(_coinciden(texto, fuertes))


def categoria_de(porcentaje, cfg):
    """Clasifica un porcentaje como Compatible, Relacionada o Descartada."""
    try:
        minima = int(cfg.get("compatibilidad_minima", COMPATIBILIDAD_MINIMA_DEFECTO))
        relacionada = int(cfg.get("compatibilidad_relacionada", COMPATIBILIDAD_RELACIONADA_DEFECTO))
    except (TypeError, ValueError):
        minima, relacionada = COMPATIBILIDAD_MINIMA_DEFECTO, COMPATIBILIDAD_RELACIONADA_DEFECTO
    if porcentaje >= minima:
        return CATEGORIA_COMPATIBLE
    if porcentaje >= relacionada:
        return CATEGORIA_RELACIONADA
    return CATEGORIA_DESCARTADA


def puntuar(oferta, cfg):
    """Puntua una oferta contra el perfil y devuelve su compatibilidad.

    Devuelve un dict con 'porcentaje' (0-100), 'puntos', 'categoria'
    (Compatible/Relacionada/Descartada), 'familia', 'motivo' (por que se
    descarto o se limito, si aplica), las palabras que sumaron en
    'fuertes'/'medias'/'contexto', las que restaron en 'castigos' y la
    palabra culpable en 'excluida' (o None si no hubo).

    Solo se puntua el TITULO: la ubicacion decide la zona, no la naturaleza
    del puesto.
    """
    cfg = cfg or {}
    listas = _listas(cfg)
    texto = sin_acentos(str(oferta.get("titulo", "")))
    resultado = {
        "porcentaje": 0,
        "puntos": 0,
        "categoria": CATEGORIA_DESCARTADA,
        "familia": FAMILIA_NINGUNA,
        "motivo": "",
        "fuertes": [],
        "medias": [],
        "contexto": [],
        "castigos": [],
        "excluida": None,
    }

    # 1) Rubros ajenos: los duros anulan siempre; los sectores de contexto
    #    solo si no son un añadido con evidencia del area.
    incompatibles = _coinciden(texto, listas["incompatibles"])
    mezclables = [
        palabra for palabra in incompatibles
        if _sector_mezclable(palabra, cfg)
        and _es_mixto(texto, palabra, listas["fuertes"])
    ]
    duras = [p for p in incompatibles if p not in mezclables]
    if duras:
        resultado["excluida"] = duras[0]
        resultado["motivo"] = f"otro rubro: {duras[0]}"
        return resultado

    # 2) Anclas del perfil.
    clasificacion = clasificar(texto, cfg)
    if clasificacion["motivo"]:
        resultado["motivo"] = clasificacion["motivo"]
        return resultado
    ancla = clasificacion["ancla"]
    anclas_encontradas = clasificacion.get("anclas") or [ancla]
    resultado["familia"] = clasificacion["familia"]

    # 3) Evidencia positiva y su especificidad.
    fuertes = _unicos(_coinciden(texto, listas["fuertes"]))
    medias = _sin_repetir(_unicos(_coinciden(texto, listas["medias"])), fuertes)
    contexto = _sin_repetir(
        _unicos(_coinciden(texto, listas["contexto"])), fuertes + medias
    )
    castigos = _unicos(_coinciden(texto, listas["castigo"]))

    # 4) Exclusiones: las duras anulan; las ambiguas se atenuan solo con
    #    evidencia del area independiente de la propia frase excluida.
    especificos = [
        p for p in fuertes + medias + contexto + anclas_encontradas
        if p and not _generica(p, listas["genericas"])
    ]
    excluidas = _coinciden(texto, listas["excluidas"])
    ambiguas = _coinciden(texto, listas["ambiguas"])
    duras = [p for p in excluidas if p not in ambiguas]
    if duras:
        resultado["excluida"] = duras[0]
        resultado["motivo"] = f"otro rol o rubro: {duras[0]}"
        return resultado
    def independiente(evidencia, excluida):
        """Evidencia del area que no comparte palabras con la frase excluida."""
        palabras_evidencia = set(evidencia.split())
        palabras_excluida = set(excluida.split())
        return not (palabras_evidencia & palabras_excluida)

    sin_atenuar = [
        palabra for palabra in ambiguas
        if not any(independiente(p, palabra) for p in especificos)
    ]
    if sin_atenuar:
        resultado["excluida"] = sin_atenuar[0]
        resultado["motivo"] = f"otro rol o rubro: {sin_atenuar[0]}"
        return resultado
    if ambiguas:
        resultado["motivo"] = f"exclusion atenuada: {', '.join(ambiguas)}"

    # 5) Puntos.
    puntos = PESO_ANCLA
    puntos += min(len(fuertes), MAX_FUERTES) * PESO_FUERTE
    puntos += min(len(medias), MAX_MEDIAS) * PESO_MEDIA
    puntos += min(len(contexto), MAX_CONTEXTO) * PESO_CONTEXTO
    puntos += len(castigos) * PESO_CASTIGO
    for sector in mezclables:
        if sector not in castigos:
            castigos.append(sector)
        puntos += PESO_CASTIGO
    if mezclables:
        resultado["motivo"] = (
            f"{resultado['motivo']}; enfoque mixto: {', '.join(mezclables)}"
            if resultado["motivo"] else f"enfoque mixto: {', '.join(mezclables)}"
        )

    # 6) Reglas de tope y piso.
    if not especificos:
        puntos = min(puntos, TOPE_SIN_EVIDENCIA)
        resultado["motivo"] = (
            f"{resultado['motivo']}; solo terminos genericos"
            if resultado["motivo"] else "solo terminos genericos"
        )
    puntos = max(PISO_CON_ANCLA, puntos)
    puntos = max(0, min(100, puntos))
    if mezclables:
        # Un sector ajeno como añadido no anula, pero tampoco compite como
        # Compatible pleno: queda en Relacionada.
        try:
            minima = int(cfg.get("compatibilidad_minima", COMPATIBILIDAD_MINIMA_DEFECTO))
        except (TypeError, ValueError):
            minima = COMPATIBILIDAD_MINIMA_DEFECTO
        puntos = min(puntos, max(0, minima - 1))
    resultado["puntos"] = puntos
    resultado["porcentaje"] = puntos
    resultado["categoria"] = categoria_de(puntos, cfg)
    resultado["fuertes"] = fuertes
    resultado["medias"] = medias
    resultado["contexto"] = contexto
    resultado["castigos"] = castigos

    # 7) Tope de senioridad (opcional por perfil).
    tope_senior = cfg.get("tope_senior", True)
    if resultado["categoria"] == CATEGORIA_COMPATIBLE and tope_senior:
        es_senior = bool(_coinciden(texto, _normalizar(SENIORIDAD)))
        es_junior = bool(_coinciden(texto, _normalizar(JUNIOR)))
        if es_senior and not es_junior:
            try:
                minima = int(cfg.get("compatibilidad_minima", COMPATIBILIDAD_MINIMA_DEFECTO))
            except (TypeError, ValueError):
                minima = COMPATIBILIDAD_MINIMA_DEFECTO
            resultado["porcentaje"] = max(0, min(resultado["porcentaje"], minima - 1))
            resultado["categoria"] = categoria_de(resultado["porcentaje"], cfg)
            resultado["motivo"] = (
                f"puesto senior; {resultado['motivo']}"
                if resultado["motivo"]
                else "puesto senior"
            )
    if resultado["categoria"] == CATEGORIA_DESCARTADA and not resultado["motivo"]:
        resultado["motivo"] = "pocas coincidencias con el perfil"
    return resultado
