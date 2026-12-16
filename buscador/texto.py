"""Utilidades de texto compartidas por todo el buscador.

Centraliza lo que antes estaba duplicado en varios modulos:

- `sin_acentos`: minusculas y sin tildes/diacriticos (idempotente).
- `compilar`: convierte una lista de palabras en patrones regex con limite
  inicial y terminaciones permitidas, con cache por lista.
- `clave_url`: normaliza una URL para usarla como clave de diccionarios.

No importa nada del proyecto: cualquier modulo puede usarlo sin ciclos.
"""
import functools
import re
import unicodedata


def sin_acentos(texto):
    """Convierte el texto a minusculas y elimina tildes/diacriticos."""
    forma = unicodedata.normalize("NFKD", str(texto).lower())
    return "".join(c for c in forma if not unicodedata.combining(c))


@functools.lru_cache(maxsize=256)
def compilar(palabras):
    """Compila una tupla de palabras a patrones con limite inicial.

    Cada palabra se busca desde un limite de palabra y admite terminaciones:
    "help desk" coincide con "Help Desk" e "informatic" con "informatica".
    Las palabras de 3 letras o menos se comparan exactas para que "n1" no
    coincida dentro de "Fun1dad" ni "sr" dentro de "sra".
    """
    patrones = []
    for palabra in palabras:
        partes = [re.escape(p) for p in palabra.split()]
        if not partes:
            continue
        cuerpo = r"\s+".join(partes)
        if len(palabra) <= 3 and " " not in palabra:
            patrones.append(re.compile(r"\b" + cuerpo + r"\b"))
        else:
            patrones.append(re.compile(r"\b" + cuerpo + r"\w*"))
    return tuple(patrones)


def clave_url(url):
    """Normaliza una URL para usarla como clave: sin #final, sin espacios y en minusculas."""
    return (url or "").split("#", 1)[0].strip().lower()
