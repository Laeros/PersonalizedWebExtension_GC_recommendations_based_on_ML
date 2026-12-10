# Demo ejecutable: ruta por temas en Google Classroom

El demo usa el sistema real: la extensión de Chrome con el panel nuevo, el backend FastAPI con PostgreSQL y el contenido que generó el pipeline con autocorrección a partir de los sílabos de Arquitectura de Software (2024-I) y Cálculo I (2022-II).

## Requisitos

- Windows con PostgreSQL 15 o superior instalado en `C:\Program Files\PostgreSQL` (el demo no usa tu base de datos ni tus credenciales: crea su propio servidor).
- El entorno de Python del backend (`01-backend\.venv`) y la extensión compilada para el demo en `02-extension-frontend\dist-demo`. La carpeta `dist` es la compilación del piloto (apunta a Render) y no sirve para el demo. Para compilar el demo, desde `02-extension-frontend`:

  ```powershell
  $env:HCAI_OUT_DIR = 'dist-demo'; $env:VITE_API_BASE_URL = 'http://localhost:8000'; $env:VITE_GOOGLE_CLIENT_ID = ''
  npm run build
  ```
- Google Chrome o Chromium.

## Iniciar

1. Desde `01-backend`:

   ```powershell
   powershell -ExecutionPolicy Bypass -File demo\iniciar_demo.ps1
   ```

   La primera vez crea un servidor PostgreSQL propio en `demo\pgdata` (puerto 5433, solo localhost). Luego carga el contenido de `demo\semilla` y deja el backend en http://localhost:8000. Para detenerlo, Ctrl+C. El servidor de base de datos se detiene con `demo\detener_demo.ps1`.

2. En Chrome, abre `chrome://extensions`, activa el **Modo de desarrollador**, pulsa **Cargar descomprimida** y elige la carpeta `02-extension-frontend\dist-demo`. Si ya tienes cargada la extensión del piloto, desactívala antes: las dos tienen el mismo ID y Chrome solo admite una a la vez.

3. Abre http://localhost:8000/demo-classroom/ (la maqueta de Classroom). Pulsa **Mi ruta** en la esquina inferior derecha. El demo no pide inicio de sesión con Google: usa el correo de la maqueta.

## Guion sugerido para la presentación

1. **Mis cursos.** El panel lee las tarjetas de Classroom y las empareja con la malla. Arquitectura y Cálculo aparecen como **Listo** (sílabo en caché), Programación Web I pide subir el sílabo y Club de ajedrez no está en la malla. Marca un curso y pulsa **Agregar**.
2. **Nivelación.** Elige «Quiero repasar» o «Comprobarlo» en una competencia previa: nada bloquea la ruta.
3. **Mi ruta.** El siguiente paso arriba; debajo, los temas del sílabo con su estado. Los temas con prerrequisitos aparecen bloqueados hasta completar los anteriores.
4. **Tema.** Explicación corta, ejemplo plegado y la cita literal del sílabo que respalda el tema.
5. **Comprobar.** Una pregunta a la vez. El backend corrige y explica la opción elegida; la etiqueta indica si la pregunta se verificó con SymPy o a ciegas. Se puede reportar una pregunta.
6. **Cierre de tema.** Nivel alcanzado frente al esperado, conceptos por reforzar y el repaso como recomendación (principal o secundaria), nunca como «riesgo».
7. **Practicar.** Ejercicios con tres pistas graduadas.
8. **Ya lo sé.** Prueba de suficiencia para saltar un tema que ya se domina.
9. **Demostrar.** Al terminar los temas de una unidad se habilita su reto integrador.
10. **Sílabo nuevo (opcional).** Subir un PDF en un curso «Sin sílabo» lanza el pipeline con Gemini. Tarda entre 40 y 60 minutos por sílabo (estructura, temas, nivelación y retos) y el panel muestra el avance. Si el PDF es de otro curso, el panel lo rechaza y dice de qué curso es.

## Agregar sílabos y cuota de Gemini

- **Desde el panel.** En Mis cursos, cada curso de la malla sin sílabo muestra «Sube el sílabo de este curso en PDF». Si el mismo sílabo ya lo subió otro estudiante, el curso queda listo al instante (caché por institución, código, periodo y hash del texto).
- **Varias claves del proyecto.** En `01-backend\.env`, además de `GEMINI_API_KEY`, se pueden poner claves adicionales separadas por comas en `GEMINI_API_KEYS`. Si una clave agota su cuota diaria en un modelo, el backend pasa a la siguiente sin interrumpir la generación.
- **Clave propia del estudiante.** Si se agotan todas las claves del proyecto, la generación queda **en pausa** con lo ya generado guardado. El panel ofrece «Tu clave de Gemini (opcional)»: el estudiante pega una clave gratuita de Google AI Studio (aistudio.google.com/apikey) y pulsa «Continuar la generación». La clave se guarda solo en ese navegador, el service worker la envía al backend únicamente al subir un sílabo o reanudarlo, y el backend la usa para esa generación sin guardarla ni registrarla. También se puede configurar antes, en «Usar mi propia clave de Gemini».
- **Reanudar.** `POST /api/v1/silabos/{id}/reanudar` continúa desde donde quedó, sin repetir la estructura ni los temas ya generados.
- **En producción** la conexión entre la extensión y el backend debe ser HTTPS, porque la clave viaja en una cabecera.

## Regenerar el contenido

```powershell
.venv\Scripts\python -m scripts.generar_contenido_demo      # se puede reanudar; tarda 1 a 2 horas
powershell -ExecutionPolicy Bypass -File demo\iniciar_demo.ps1   # vuelve a cargar la semilla
```

## Recorrido automático

Con el backend del demo encendido, desde `02-extension-frontend`:

```powershell
node tests\e2e\demo-recorrido.mjs <carpeta para capturas>
```

Abre Chromium con la extensión, recorre Mis cursos, Nivelación, Mi ruta, Tema, Comprobar, Cierre y Practicar, y guarda una captura de cada pantalla.
