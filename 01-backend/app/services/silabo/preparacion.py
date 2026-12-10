"""Etapa 0 del pipeline del sílabo: preparación determinista, sin IA.

Extrae el texto del PDF, elimina los datos personales del docente, detecta los metadatos que
se pueden leer con reglas, calcula la identidad del sílabo (clave de la caché) y clasifica el
curso como procedimental o conceptual.

Solo el texto ya redactado puede salir del backend hacia Gemini (sección 11 de la especificación).
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from pypdf import PdfReader

VERSION_PREPARACION = "prep-v1"

# Correo que puede venir partido en dos líneas por el PDF ("nombre@ulasalle.\nedu.pe").
_EMAIL = re.compile(r"[\w.+-]+@(?:[a-z0-9-]+\.[ \t]*\n?[ \t]*)+[a-z]{2,}")
# Celulares peruanos (9 dígitos que empiezan con 9), con o sin espacios.
_TELEFONO = re.compile(r"(?<!\d)9\d{2}[ -]?\d{3}[ -]?\d{3}(?!\d)")
# Viñetas que pypdf entrega como caracteres de uso privado (por ejemplo, U+F0B7).
_VINETA = re.compile(r"[-•▪●◦]")
# "del" antes que "de" y palabra completa: con "de|del", un apellido "del X" se cortaba en "de" y X no se retiraba.
_PALABRA_NOMBRE = r"(?:[A-ZÁÉÍÓÚÑ][a-záéíóúñü]+|del|de|las|la|los|y)(?![A-Za-záéíóúñü])"
_NOMBRE = re.compile(rf"{_PALABRA_NOMBRE}(?:[ \t]+{_PALABRA_NOMBRE}){{1,6}}")
_PARTICULAS = {"de", "del", "la", "las", "los", "y"}
_PALABRA_SUELTA = re.compile(r"[A-ZÁÉÍÓÚÑ][a-záéíóúñü]+")
_RESTO_NOMBRE = re.compile(
    r"\[DOCENTE\](?:[ \t]*\n?[ \t]*[A-ZÁÉÍÓÚÑ][a-záéíóúñü]+){1,2}(?=[ \t]*\n?[ \t]*(?:CORREO|Correo|E-mail|Email)\b)")
# Etiquetas de la tabla de datos generales que pueden aparecer junto al nombre del docente.
_ETIQUETAS = re.compile(r"\b(Práctica|Teoría|Laboratorio|CORREO|Correo|E-mail|Email|HORAS|II\.)")

_CODIGO = re.compile(r"(?<![\d.])\d\.\d{1,2}\.\d{1,2}\.\d{2}(?![\d.])")
_PERIODO = re.compile(r"\b(20\d{2})\s*-\s*(II|I|2|1)\b")
# El PDF a veces separa las letras del romano ("UNIDAD I II" en lugar de "UNIDAD III").
_UNIDAD = re.compile(r"\bUNIDAD\s+((?:[IVX][ \t]?){1,4})(?![a-záéíóúñ])")
# Encabezados de la tabla de datos generales: si aparecen, la sección de competencias ya terminó.
_ENCABEZADO_DATOS = re.compile(r"\b(FACULTAD|SEMESTRE|CR[ÉE]DITOS|PERIODO|C[ÓO]DIGO|DOCENTE|CORREO|PRE\s*REQUISITO)\b")
_ENCABEZADO_ROMANO = re.compile(r"\n\s*[IVX]{1,5}\.\s+[A-ZÁÉÍÓÚÑ]")

# Señales de contenido matemático (verificable con SymPy).
_SENALES_PROCEDIMENTALES = [
    "límite", "limite", "derivada", "integral", "ecuaci", "inecuaci", "función", "funciones",
    "matriz", "matrices", "teorema", "asíntota", "continuidad", "dominio", "rango", "calcular",
    "probabilidad", "vector", "polinomio", "trigonometr", "logaritm", "sucesi", "serie",
]


@dataclass
class ResultadoRedaccion:
    texto: str
    nombres_docente: list[str]  # Solo en memoria, para pruebas; nunca se guarda ni se registra.
    correos_eliminados: int
    telefonos_eliminados: int
    dominio_institucional: str | None


@dataclass
class MetadatosSilabo:
    codigo: str | None
    periodo: str | None
    nombre_curso: str | None
    prerrequisito_declarado: str | None
    area_formacion: str | None
    competencias_previas: list[str] = field(default_factory=list)
    unidades: list[str] = field(default_factory=list)


@dataclass
class SilaboPreparado:
    texto_redactado: str
    metadatos: MetadatosSilabo
    dominio_institucional: str | None
    hash_texto: str
    tipo: str  # "procedimental" | "conceptual"
    puntaje_procedimental: float
    version: str = VERSION_PREPARACION

    @property
    def identidad(self) -> tuple[str | None, str | None, str | None, str]:
        """Clave de la caché: (institución, código, periodo, hash del texto normalizado)."""
        return (self.dominio_institucional, self.metadatos.codigo, self.metadatos.periodo, self.hash_texto)


# --------------------------------------------------------------------------- extracción

def extraer_texto_pdf(origen: str | Path | bytes) -> str:
    """Devuelve el texto del PDF, página por página."""
    if isinstance(origen, (bytes, bytearray)):
        import io

        lector = PdfReader(io.BytesIO(origen))
    else:
        lector = PdfReader(str(origen))
    paginas = [(p.extract_text() or "") for p in lector.pages]
    return "\n".join(paginas)


def limpiar_texto(texto: str) -> str:
    """Normaliza Unicode, viñetas y espacios sin perder los saltos de línea."""
    texto = unicodedata.normalize("NFC", texto)
    texto = _VINETA.sub("-", texto)
    lineas = []
    for linea in texto.splitlines():
        linea = re.sub(r"[ \t ]+", " ", linea).strip()
        if re.fullmatch(r"\d{1,2}", linea):  # número de página suelto
            continue
        lineas.append(linea)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lineas)).strip()


def normalizar_para_comparar(texto: str) -> str:
    """Forma canónica para comparar citas y calcular el hash: sin tildes, minúsculas y un espacio."""
    # El PDF parte palabras compuestas al final de línea ("Modelo-Vista-\nControlador").
    texto = re.sub(r"(\w)-[ \t]*\n[ \t]*(\w)", r"\1-\2", texto)
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = texto.casefold()
    texto = texto.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    texto = re.sub(r"[‐-―]", "-", texto)
    return re.sub(r"\s+", " ", texto).strip()


# --------------------------------------------------------------------------- redacción

def _nombres_docente(texto: str) -> list[str]:
    nombres = []
    for m in re.finditer(r"DOCENTES?\s*:", texto, flags=re.IGNORECASE):
        if texto[max(0, m.start() - 9):m.start()].lower().endswith("firma del "):
            continue
        bloque = texto[m.end():m.end() + 300]
        en_bloque = False
        for linea in bloque.splitlines():
            linea = linea.strip()
            if not linea:
                continue
            corte = _ETIQUETAS.search(linea)
            candidato = linea[:corte.start()].strip() if corte else linea
            encontrado = _NOMBRE.search(candidato)
            if encontrado and encontrado.start() <= 6:  # admite un título previo ("Mg.", "Dr.")
                nombres.append(encontrado.group(0).strip())
                en_bloque = True
            elif en_bloque and _PALABRA_SUELTA.fullmatch(candidato):
                # Apellido que el PDF pasó solo a la línea siguiente ("Nombre Apellido\nApellido2 CORREO: ...").
                nombres[-1] = f"{nombres[-1]} {candidato}"
            elif corte or ":" in linea:
                break
            if corte:
                break
    return list(dict.fromkeys(nombres))


def redactar(texto: str) -> ResultadoRedaccion:
    """Elimina nombre, correo y teléfono del docente. Devuelve el texto listo para enviar a Gemini."""
    correos = _EMAIL.findall(texto)
    dominio = None
    if correos:
        dominio = re.sub(r"\s+", "", correos[0]).split("@", 1)[1].lower()
    nombres = _nombres_docente(texto)

    salida, n_correos = _EMAIL.subn("[CORREO]", texto)
    salida, n_telefonos = _TELEFONO.subn("[TELÉFONO]", salida)
    for nombre in sorted(nombres, key=len, reverse=True):
        salida = re.sub(re.escape(nombre).replace(r"\ ", r"\s+"), "[DOCENTE]", salida)
        # Apariciones sueltas de nombres o apellidos del docente en otras partes del sílabo.
        for parte in nombre.split():
            if parte.lower() not in _PARTICULAS and len(parte) >= 3:
                salida = re.sub(rf"(?<![\w\[]){re.escape(parte)}(?!\w)", "[DOCENTE]", salida)
    salida = re.sub(r"\[DOCENTE\](?:\s+(?:de|del|la|los|y)?\s*\[DOCENTE\])+", "[DOCENTE]", salida)
    # Defensa adicional: palabras con mayúscula que quedan pegadas al marcador antes de una etiqueta
    # (un apellido que no se detectó como parte del nombre).
    salida = _RESTO_NOMBRE.sub("[DOCENTE]", salida)
    return ResultadoRedaccion(salida, nombres, n_correos, n_telefonos, dominio)


# --------------------------------------------------------------------------- metadatos

def _entre(texto: str, inicio: str, fin: str) -> str | None:
    m = re.search(rf"{inicio}(.*?){fin}", texto, flags=re.DOTALL | re.IGNORECASE)
    return re.sub(r"\s+", " ", m.group(1)).strip(" :") if m else None


def _seccion(texto: str, titulo: str) -> str | None:
    m = re.search(titulo, texto, flags=re.IGNORECASE)
    if not m:
        return None
    resto = texto[m.end():]
    fin = _ENCABEZADO_ROMANO.search(resto)
    return resto[:fin.start()] if fin else resto


def _competencias_previas(texto: str) -> list[str]:
    seccion = _seccion(texto, r"COMPETENCIAS\s+PREVIAS(?:\s+NECESARIAS)?")
    if not seccion:
        return []
    seccion = re.sub(r"^.*?(?:estudiante|alumno)\s*:", "", seccion.strip(), count=1, flags=re.DOTALL | re.IGNORECASE)
    encabezado = _ENCABEZADO_DATOS.search(seccion)
    if encabezado:  # el PDF intercala la tabla de datos generales después de la sección
        seccion = seccion[:encabezado.start()]
    partes = re.split(r"\n\s*-\s*|(?<=\.)\s+(?=[A-ZÁÉÍÓÚÑ])", seccion)
    items = [re.sub(r"\s+", " ", p).strip(" -") for p in partes]
    # Se descartan las frases introductorias ("Antes de iniciar el curso el estudiante debería tener:").
    return [i for i in items if len(i) > 15 and not i.endswith(":")]


_ROMANOS = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}


def extraer_metadatos(texto: str) -> MetadatosSilabo:
    codigo = _CODIGO.search(texto)
    periodo = _PERIODO.search(texto)
    if periodo:
        anio, ciclo = periodo.groups()
        periodo_txt = f"{anio}-{ {'1': 'I', '2': 'II'}.get(ciclo, ciclo) }".replace(" ", "")
    else:
        periodo_txt = None
    nombre = re.search(r"S[IÍ]LABO\s+DEL\s+CURSO\s+(?:DE\s+)?([^\n]+)", texto, flags=re.IGNORECASE)
    prerreq = _entre(texto, r"REQUISITO\s*\(\s*s\s*\)", r"\bPERIODO\b")
    area = _entre(texto, r"[ÁA]REA\s+DE\s+FORMACI[ÓO]\s*N?", r"\b(?:TIPO|CARRERA|SEMESTRE)\b")
    romanos = {re.sub(r"\s+", "", u) for u in _UNIDAD.findall(texto)}
    unidades = sorted((u for u in romanos if u in _ROMANOS), key=lambda r: _ROMANOS[r])
    return MetadatosSilabo(
        codigo=codigo.group(0) if codigo else None,
        periodo=periodo_txt,
        nombre_curso=nombre.group(1).strip() if nombre else None,
        prerrequisito_declarado=prerreq,
        area_formacion=area,
        competencias_previas=_competencias_previas(texto),
        unidades=unidades,
    )


# --------------------------------------------------------------------------- clasificación e identidad

def puntaje_procedimental(texto: str) -> float:
    """Señales matemáticas por cada 1000 palabras."""
    normal = normalizar_para_comparar(texto)
    palabras = max(1, len(normal.split()))
    senales = {normalizar_para_comparar(s) for s in _SENALES_PROCEDIMENTALES}
    hits = sum(len(re.findall(rf"\b{re.escape(s)}", normal)) for s in senales)
    return round(1000 * hits / palabras, 2)


def clasificar(texto: str, area_formacion: str | None, umbral: float = 15.0) -> tuple[str, float]:
    puntaje = puntaje_procedimental(texto)
    ciencias_basicas = bool(area_formacion and "ciencias" in normalizar_para_comparar(area_formacion))
    tipo = "procedimental" if puntaje >= umbral or (ciencias_basicas and puntaje >= umbral / 2) else "conceptual"
    return tipo, puntaje


def hash_texto(texto_redactado: str) -> str:
    return hashlib.sha256(normalizar_para_comparar(texto_redactado).encode("utf-8")).hexdigest()


def preparar(origen: str | Path | bytes) -> SilaboPreparado:
    """Etapa 0 completa a partir de un PDF (ruta o bytes)."""
    texto = limpiar_texto(extraer_texto_pdf(origen))
    redaccion = redactar(texto)
    metadatos = extraer_metadatos(redaccion.texto)
    tipo, puntaje = clasificar(redaccion.texto, metadatos.area_formacion)
    return SilaboPreparado(
        texto_redactado=redaccion.texto,
        metadatos=metadatos,
        dominio_institucional=redaccion.dominio_institucional,
        hash_texto=hash_texto(redaccion.texto),
        tipo=tipo,
        puntaje_procedimental=puntaje,
    )
