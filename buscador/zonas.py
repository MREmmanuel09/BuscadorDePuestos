"""Filtro de zona compartido por la busqueda y la interfaz.

Antes cada parte comparaba subcadenas por su cuenta: la busqueda miraba
titulo + ubicacion y la tabla solo la ubicacion. Aqui vive una sola regla:

- Se rechaza una ubicacion que pertenezca a otro pais (`ubicaciones_excluidas`).
- Se acepta si alguna zona del perfil aparece en la ubicacion.
- El pais del perfil (`pais`) se acepta solo cuando la ubicacion no trae otra
  ciudad o provincia: "Costa Rica" si, "Limon, Costa Rica" no (salvo que
  Limon sea una zona del perfil).
- Las marcas de trabajo remoto no cuentan como ciudad.
"""
import re

from texto import sin_acentos

PAIS_DEFECTO = "Costa Rica"

# Marcas de ubicaciones fuera del pais del perfil. Es data configurable
# (`ubicaciones_excluidas`), no logica: para otro pais se ajusta la lista.
UBICACIONES_EXCLUIDAS_DEFECTO = [
    # Estados y regiones de EE. UU. que se confunden con zonas locales
    "ca", "tx", "ny", "fl", "wa", "il", "az", "co", "ga", "nc", "va", "oh",
    "mi", "pa", "nj", "ma", "or", "ut", "nv", "tn", "mo", "in", "wi", "mn",
    "california", "texas", "new york", "florida", "washington", "illinois",
    "arizona", "colorado", "georgia", "virginia", "ohio", "michigan",
    "pennsylvania", "new jersey", "massachusetts", "oregon", "utah", "nevada",
    # Paises y regiones
    "mexico", "guatemala", "el salvador", "honduras", "nicaragua", "panama",
    "colombia", "peru", "ecuador", "chile", "argentina", "venezuela",
    "bolivia", "paraguay", "uruguay", "espana", "spain", "portugal", "india",
    "filipinas", "philippines", "brasil", "brazil", "puerto rico",
    "republica dominicana", "dominican republic", "canada", "usa",
    "united states", "estados unidos", "uk", "reino unido", "germany",
    "alemania", "france", "francia", "italy", "italia", "poland", "polonia",
    "netherlands", "holanda", "belgium", "belgica", "japan", "japon",
    "china", "korea", "corea", "australia", "south africa", "sudafrica",
]

# Palabras que indican trabajo remoto: no son una ciudad.
REMOTAS_DEFECTO = ("remoto", "teletrabajo", "hibrido", "remote", "home office")


def _segmentos(ubicacion):
    """Parte una ubicacion por comas y separadores en tramos normalizados."""
    return [
        sin_acentos(tramo).strip()
        for tramo in re.split(r"[,;/|]", str(ubicacion or ""))
        if tramo.strip()
    ]


def es_extranjera(ubicacion, pais=None, descartar=None):
    """Indica si la ubicacion pertenece a un pais fuera del perfil.

    Los codigos cortos ("CA", "TX") solo se comparan contra un tramo completo
    para que "Costa Rica" no choque con "CO"; los nombres largos se buscan en
    todo el texto con limite de palabra.
    """
    pais_n = sin_acentos(pais or PAIS_DEFECTO)
    marcas = [sin_acentos(m) for m in (descartar or UBICACIONES_EXCLUIDAS_DEFECTO)]
    texto = sin_acentos(ubicacion)
    for tramo in _segmentos(ubicacion):
        if pais_n and (tramo == pais_n or pais_n in tramo):
            continue
        if tramo in marcas:
            return True
    for marca in marcas:
        if len(marca) > 3 and re.search(r"\b" + re.escape(marca) + r"\b", texto):
            return True
    return False


def en_zona(oferta, zonas, cfg=None):
    """Decide si una oferta pertenece a las zonas del perfil.

    `oferta` puede traer solo 'ubicacion' (lo normal) o un 'titulo' cuando la
    fuente no da ubicacion. Con `zonas` vacio se acepta todo lo que no sea
    extranjero.
    """
    cfg = cfg or {}
    ubicacion = str(oferta.get("ubicacion") or "").strip()
    titulo = str(oferta.get("titulo") or "").strip()
    texto = sin_acentos(ubicacion or titulo)
    if not texto:
        return False
    if es_extranjera(
        ubicacion or titulo,
        cfg.get("pais"),
        cfg.get("ubicaciones_excluidas"),
    ):
        return False
    zonas_n = [sin_acentos(str(z)).strip() for z in (zonas or []) if str(z).strip()]
    if not zonas_n:
        return True
    if any(z in texto for z in zonas_n):
        return True
    pais = sin_acentos(cfg.get("pais") or PAIS_DEFECTO)
    if not pais or pais not in texto:
        return False
    remotos = [
        sin_acentos(r)
        for r in (cfg.get("palabras_remoto") or REMOTAS_DEFECTO)
    ]
    resto = [
        tramo for tramo in _segmentos(ubicacion)
        if tramo != pais
        and pais not in tramo
        and not any(r in tramo for r in remotos)
    ]
    return not resto


def es_remota(oferta, palabras_remoto=None):
    """Indica si el titulo o la ubicacion contienen alguna marca de remoto."""
    palabras = palabras_remoto or REMOTAS_DEFECTO
    texto = sin_acentos(
        f"{oferta.get('titulo', '')} {oferta.get('ubicacion', '')}"
    )
    return any(
        sin_acentos(str(palabra)) in texto
        for palabra in palabras
        if str(palabra).strip()
    )
