"""Catálogo sintético de materiales para pruebas (NO son datos reales de la tesis)."""
from app.services.recommender_service import Material

CATALOG = [
    Material("M01", "Depuración con breakpoints", "depuracion breakpoints errores traza ejecucion paso depurador"),
    Material("M02", "Manejo de excepciones", "excepciones try except errores depuracion manejo captura"),
    Material("M03", "Variables y tipos", "variables tipos enteros cadenas asignacion operadores"),
    Material("M04", "Bucles for y while", "bucles for while iteracion contador condicion"),
    Material("M05", "Funciones y parámetros", "funciones parametros retorno argumentos alcance"),
    Material("M06", "Recursión", "recursion caso base pila llamadas funciones"),
    Material("M07", "Listas y diccionarios", "listas diccionarios indices claves valores estructuras"),
    Material("M08", "Pruebas unitarias", "pruebas unitarias assert pytest cobertura errores"),
    Material("M09", "Archivos y CSV", "archivos lectura escritura csv rutas formato"),
    Material("M10", "Clases y objetos", "clases objetos atributos metodos herencia encapsulamiento"),
    Material("M11", "Algoritmos de ordenamiento", "ordenamiento burbuja seleccion complejidad listas comparacion"),
    Material("M12", "Control de versiones", "git commit rama merge repositorio versiones"),
]

RESOURCE_TYPES = {
    "M01": "DEBUGGING_EXERCISE", "M02": "BASE_READING", "M03": "BASE_READING", "M04": "PRACTICE_QUIZ",
    "M05": "VIDEO", "M06": "BASE_READING", "M07": "PRACTICE_QUIZ", "M08": "DEBUGGING_EXERCISE",
    "M09": "BASE_READING", "M10": "VIDEO", "M11": "PROJECT", "M12": "VIDEO",
}
