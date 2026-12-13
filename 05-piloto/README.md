# Piloto: despliegue y operación

Arquitectura del piloto (todo en planes gratuitos):

| Pieza | Servicio | Notas |
|---|---|---|
| Base de datos | Neon (PostgreSQL), región AWS US East 2 (Ohio) | Se duerme sin uso y despierta en menos de un segundo |
| Backend FastAPI | Render, servicio web gratuito, región Ohio | Se duerme tras 15 minutos sin peticiones; despertar tarda hasta un minuto |
| Extensión | Chrome en modo desarrollador | Cada estudiante carga la carpeta `dist` (ver `GUIA_ESTUDIANTE.md`). ID fijo: `ebpakhpdbelkgefipjmfncijkgemngfe` |
| Identidad | Inicio de sesión con Google (solo correo) | Restringido a `@ulasalle.edu.pe`; el avance acompaña al estudiante en cualquier computadora |
| IA | Gemini, nivel gratuito | Solo para generar sílabos nuevos; los del piloto se generan antes |

## 1. Base de datos en Neon

1. En Neon, «Create project»: nombre `HCAI`, región **AWS US East 2 (Ohio)**. Deja activado solo **Postgres database**; Object storage, Functions, AI gateway, Realtime y Better Auth no se usan.
2. No uses el «Agent prompt» que Neon muestra al crear el proyecto (`neon init` / `neon deploy` está pensado para aplicaciones JavaScript y crearía archivos que este backend no usa). Pulsa «Go to project» > **Connect** y copia la cadena de conexión (puede ser la «pooled»). Sirve tal cual: el backend la convierte al formato que necesita.
3. Guárdala en `01-backend/.env.produccion` (este archivo no se sube al repositorio y no hay que pegarla en ningún chat):

   ```
   DATABASE_URL=postgresql://...
   ```

4. Carga los sílabos generados (crea las tablas si faltan; se puede repetir):

   ```powershell
   cd 01-backend
   .venv\Scripts\python -m scripts.cargar_semilla --env .env.produccion piloto/semilla demo/semilla
   ```

5. Guarda la preparación (etapa 0, sin IA) de esos sílabos a partir de los PDF. Sin ella, el repaso adaptativo funciona con el material del propio tema pero no puede pedir a Gemini la explicación alternativa de un concepto fallado. Solo se guarda si el hash del texto coincide con el sílabo cargado:

   ```powershell
   .venv\Scripts\python -m scripts.completar_preparacion --env .env.produccion ../00-especificaciones/Silabos
   ```

## 2. Código en GitHub (repositorio privado)

Render despliega desde un repositorio. El `.gitignore` de la raíz deja fuera los sílabos en PDF (tienen datos de los docentes), la tesis en PDF, los `.env`, los entornos virtuales y las exportaciones del piloto.

1. En GitHub crea un repositorio **privado** vacío.
2. Desde la raíz del proyecto:

   ```powershell
   git init -b main
   git add .
   git commit -m "Piloto de la ruta por temas"
   git remote add origin https://github.com/<usuario>/<repositorio>.git
   git push -u origin main
   ```

## 3. Inicio de sesión con Google

Los alcances que se piden (`openid` y `email`) no son sensibles: Google no exige verificar la aplicación. La extensión no obtiene acceso a Classroom, Drive ni Gmail; solo recibe un token firmado que dice qué cuenta inició sesión, y el backend lo verifica.

1. En https://console.cloud.google.com crea un proyecto (o usa el de AI Studio).
2. **Google Auth Platform > Branding**: nombre «Ruta de aprendizaje», correo de asistencia. **Audience**: «External» y pulsa **Publish app** («In production»). Si se deja en «Testing», solo pueden entrar hasta 100 usuarios de prueba y la sesión de Google caduca a los 7 días.
3. **Data access**: agrega los alcances `openid` y `.../auth/userinfo.email`.
4. **Clients > Create client**: tipo **Web application**. En «Authorized redirect URIs» agrega exactamente:

   ```
   https://ebpakhpdbelkgefipjmfncijkgemngfe.chromiumapp.org/
   ```

5. Copia el **Client ID** (termina en `.apps.googleusercontent.com`). No hace falta el secreto. Ese ID va en `GOOGLE_CLIENT_ID` (Render) y en `VITE_GOOGLE_CLIENT_ID` (compilación de la extensión).

El ID de la extensión es fijo porque `manifest.json` lleva la clave pública (`key`). La clave privada está en `05-piloto/secretos/clave-extension.pem`, fuera del repositorio: guárdala, hace falta si algún día se publica en la Chrome Web Store con el mismo ID.

## 4. Backend en Render

1. En Render, «New > Blueprint», elige el repositorio. Render lee `render.yaml` y crea el servicio `ruta-hcai-backend` en Ohio.
2. Completa las variables marcadas como secretas:
   - `DATABASE_URL`: la cadena de Neon.
   - `GOOGLE_CLIENT_ID`: el ID de cliente del paso 3.
   - `SECRET_SALT`: 64 caracteres al azar (por ejemplo, el resultado de `python -c "import secrets; print(secrets.token_hex(32))"`). **No debe cambiar durante el piloto**: si cambia, nadie podrá recuperar su progreso.
   - `GEMINI_API_KEY`: la clave del proyecto. `GEMINI_API_KEYS`, opcional, con claves adicionales separadas por comas.
3. Cuando termine el despliegue, abre `https://<servicio>.onrender.com/vivo`: debe responder `{"status":"ok"}`.
4. Opcional, para que los estudiantes no esperen a que el servidor despierte: en cron-job.org crea una tarea que llame a `https://<servicio>.onrender.com/vivo` cada 10 minutos entre las 7:00 y las 23:00. `/vivo` no toca la base de datos, así que Neon sigue durmiendo y no gasta horas de cómputo.

## 5. Extensión para el piloto

```powershell
cd 02-extension-frontend
$env:VITE_API_BASE_URL = "https://<servicio>.onrender.com"
$env:VITE_GOOGLE_CLIENT_ID = "<id de cliente>.apps.googleusercontent.com"
$env:VITE_CONTACTO_INVESTIGADOR = "<correo de contacto para el consentimiento>"
npm run build
```

La compilación agrega el dominio de Render a los permisos de la extensión. Comprime la carpeta `dist` en `ruta-de-aprendizaje.zip` y entrégala a los participantes junto con `GUIA_ESTUDIANTE.md`.

Antes de entregarla, pruébala con tu propia cuenta en classroom.google.com: que el panel detecte tu correo y lea las tarjetas de tus cursos. Si algo no aparece, los selectores están en `02-extension-frontend/src/content/domObserver.ts`.

## 6. Operación durante el piloto

- **Consentimiento.** El panel lo pide antes de crear la sesión; sin él no se envía telemetría ni se guarda nada.
- **Retiro.** El estudiante puede retirarse desde el panel («Retirarme del estudio y borrar mis datos»).
- **Identidad.** La primera vez en cada computadora, el panel pide «Continuar con Google» con la misma cuenta de Classroom. Después la sesión queda guardada en ese navegador. Si el estudiante cambia de computadora o reinstala la extensión, vuelve a iniciar sesión y recupera su avance; no hace falta que el investigador intervenga.
- **Computadora perdida.** Para cerrar todas las sesiones de un estudiante (su avance se conserva):

  ```powershell
  cd 01-backend
  .venv\Scripts\python -m scripts.cerrar_sesiones --env .env.produccion correo@ulasalle.edu.pe
  ```

- **Sílabos nuevos.** Un estudiante puede subir el sílabo de un curso que no esté cargado; se genera en el servidor en 40 a 60 minutos. Si se agota la cuota de Gemini, queda en pausa y puede continuar con su propia clave. Es preferible generar los sílabos antes, en local:

  ```powershell
  cd 01-backend
  .venv\Scripts\python -m scripts.generar_silabos <carpeta con PDFs> piloto/semilla
  .venv\Scripts\python -m scripts.cargar_semilla --env .env.produccion piloto/semilla
  .venv\Scripts\python -m scripts.completar_preparacion --env .env.produccion <carpeta con PDFs>
  ```

- **Repaso adaptativo.** Cuando un estudiante falla un concepto, el servidor pide a Gemini (con las claves del proyecto) una explicación alternativa y preguntas nuevas de ese concepto, una sola vez por sílabo. Tarda de 1 a 3 minutos; mientras tanto el panel muestra lo esencial del tema. Si no hay cuota, se reintenta pasados 30 minutos.

- **Exportar los datos para el análisis:**

  ```powershell
  .venv\Scripts\python -m scripts.exportar_piloto --env .env.produccion ../05-piloto/exportaciones/<fecha>
  ```

  Genera `participantes.csv`, `cursos_estudiante.csv`, `progreso_tema.csv`, `resultados_quiz.csv`, `dominio_concepto.csv`, `respuestas_sus.csv`, `reportes_pregunta.csv` y `telemetria_resumen.csv`, solo con seudónimos. También `consumo_gemini.csv` y `consumo_gemini_por_modelo.csv`: tokens de entrada, salida y razonamiento que Gemini informó al generar cada sílabo (estructura, temas, nivelación, retos y repaso), para calcular el costo real por sílabo con la tarifa de cada modelo. Solo hay datos de lo generado desde el 2026-12-13.

- **Límites de Neon (plan gratuito).** Lo que más se gasta es la **transferencia de salida** (5 GB al mes), no el almacenamiento (la base pesa unos 2 MB). En diciembre de 2026 se llegó al 90 % durante las pruebas: cada consulta del estado de un sílabo en generación (el panel la repetía cada 5 s) descargaba el documento completo del sílabo, y abrir «Mi ruta» descargaba todo el contenido del curso (unos 250 KB). Desde el 2026-12-13 esas consultas traen solo lo que se muestra y el panel consulta cada 15 s. El uso se ve en la consola de Neon, en *Usage*; el contador se reinicia cada mes. Durante una generación larga, no dejes Classroom abierto en «Mis cursos» si no hace falta.

## Sílabos cargados

| Código | Curso | Periodo | Origen |
|---|---|---|---|
| 3.5.1.21 | Arquitectura de Software | 2024-I | `demo/semilla` |
| 3.2.4.21 | Cálculo I | 2022-II | `demo/semilla` |
| 3.8.1.21 | Desarrollo de Videojuegos | 2025-II | `piloto/semilla` |
| 3.8.2.21 | Calidad de Software | 2025-II | `piloto/semilla` |
| 3.8.4.21 | Gestión de la Configuración y el Cambio | 2025-II | `piloto/semilla` |
| 3.8.5.21 | Metodología de la Investigación Científica | 2025-II | `piloto/semilla` |
| 3.8.8.21 | Web Semántica y Ontologías | 2025-II | `piloto/semilla` |

El panel empareja cada curso de Classroom con la malla por código o por nombre, y usa el sílabo más reciente de ese código. Cuando lleguen los sílabos de 2027-I, se generan y se cargan igual; los de 2025-II quedan como respaldo.
