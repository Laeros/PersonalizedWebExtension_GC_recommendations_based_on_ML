# Preparación del piloto: despliegue, seguridad y contenido

## 1. Objetivo

Llevar la extensión de su versión de demostración local a una versión que los estudiantes puedan usar desde sus propias computadoras sobre Google Classroom, con sus datos protegidos y con los instrumentos necesarios para medir los resultados del piloto.

## 2. Arquitectura de despliegue

Se eligieron servicios en planes gratuitos que se suspenden cuando no hay uso, de modo que el costo del piloto es nulo.

| Componente | Servicio | Función |
|---|---|---|
| Backend (FastAPI) | Render, servicio web | API de la ruta por temas, corrección de respuestas y registro de progreso |
| Base de datos (PostgreSQL) | Neon, región AWS US East 2 | Sílabos y su contenido generado; progreso y respuestas por estudiante seudonimizado |
| Extensión (Chrome, Manifest V3) | Instalación en modo desarrollador | Panel de la ruta dentro de Classroom |
| Generación de contenido | Gemini, nivel gratuito | Se ejecutó antes del piloto; durante el piloto solo se usa si un estudiante sube un sílabo nuevo |

El despliegue se define en un archivo de configuración versionado (`render.yaml`) y el código se publica desde un repositorio privado. El servidor y la base de datos se ubicaron en la misma región para reducir la latencia.

## 3. Identidad, seguridad y privacidad

- **Inicio de sesión con Google.** El estudiante se identifica con su cuenta institucional. Solo se solicita el permiso de conocer su correo (alcances `openid` y `email`): la extensión no accede a Classroom, Drive ni Gmail. El servidor verifica el token de Google (firma, destinatario, correo verificado y dominio `ulasalle.edu.pe`) y exige que coincida con la cuenta abierta en Classroom.
- **Seudonimización.** Con el correo verificado se calcula un seudónimo irreversible (HMAC-SHA256). El correo no se almacena. Como el seudónimo depende solo de la cuenta, el avance acompaña al estudiante en cualquier computadora.
- **Sesiones por navegador.** Tras el primer inicio de sesión, cada navegador recibe un token propio; todas las peticiones lo exigen, de modo que conocer el correo de otro estudiante no permite leer ni modificar su progreso.
- **Consentimiento informado.** Antes de cualquier registro, el panel presenta el consentimiento (propósito, datos recogidos, carácter voluntario y requisito de mayoría de edad). Sin aceptación no se crea la sesión ni se envía telemetría.
- **Derecho de retiro.** Desde el panel, el estudiante puede retirarse del estudio; esto elimina en cascada todos sus datos.
- **Datos enviados a la IA.** Solo se envía el texto del sílabo con los datos del docente retirados; nunca datos de estudiantes. Durante la preparación se corrigió el retiro de apellidos compuestos y de apellidos partidos en dos líneas; antes de esa corrección, un fragmento del apellido de un docente había llegado en el texto enviado a Gemini.

## 4. Contenido disponible para el piloto

Se procesaron los sílabos del periodo 2025-II del VIII semestre, además de los dos sílabos usados en el desarrollo. Todo el contenido pasó la estructura de autocorrección descrita en el capítulo de implementación; ningún tema quedó con contenido limitado.

| Curso | Periodo | Temas |
|---|---|---|
| Calidad de Software | 2025-II | 20 |
| Desarrollo de Videojuegos | 2025-II | 19 |
| Gestión de la Configuración y el Cambio | 2025-II | 15 |
| Metodología de la Investigación Científica | 2025-II | 15 |
| Web Semántica y Ontologías | 2025-II | 15 |
| Arquitectura de Software | 2024-I | 19 |
| Cálculo I | 2022-II | 21 |

En total se cargaron 124 temas y 176 elementos de contenido (temas, temas de nivelación y retos de unidad). Los sílabos de 2027-I se procesarán del mismo modo cuando estén disponibles.

## 5. Instrumentos de medición

- **Registro de uso:** respuestas a cada pregunta (acierto, intento, pistas usadas y tiempo), avance por tema, nivel alcanzado frente al esperado y decisiones de repaso.
- **Cuestionario SUS:** integrado en el panel (10 afirmaciones), para la prueba de aceptación CP-UAT-01.
- **Exportación:** un script genera archivos CSV con seudónimos para el análisis estadístico.

## 6. Verificación

- Pruebas automatizadas: 99 del backend (pipeline del sílabo, reglas de la ruta, manejo de claves de Gemini y verificación del inicio de sesión) y 12 de la extensión, todas aprobadas.
- Recorrido completo con la extensión real en Chromium: consentimiento, registro de cursos, ruta, tema, quiz, cierre de tema, práctica, encuesta SUS y retiro.
- Sobre el despliegue: el backend responde en Render y está conectado a Neon; los cursos se emparejan con sus sílabos; en producción se rechaza cualquier acceso sin inicio de sesión con Google; y la pantalla de inicio de sesión de Google se abre sin errores de configuración.

## 7. Limitaciones y pendientes

- La lectura de las tarjetas de cursos y del correo se validó en una réplica de Classroom; falta confirmarla en Classroom real antes de distribuir la extensión.
- El servidor gratuito se suspende tras 15 minutos sin uso y tarda cerca de un minuto en reactivarse; se mitiga con una consulta periódica durante el horario de clases.
- La distribución en modo desarrollador requiere que cada estudiante cargue la extensión manualmente; la publicación en la Chrome Web Store queda como alternativa.
- Los umbrales del nivel alcanzado y el clasificador de riesgo (entrenado con datos sintéticos) se ajustarán con los datos del piloto.
