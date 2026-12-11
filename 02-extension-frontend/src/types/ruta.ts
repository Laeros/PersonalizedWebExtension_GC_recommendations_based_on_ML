/** Contrato con la API de la ruta por temas (FastAPI: /api/v1/ruta y /api/v1/silabos). */

export const NIVELES = ['Recordar', 'Comprender', 'Aplicar', 'Analizar', 'Evaluar', 'Crear'] as const;
export type Nivel = (typeof NIVELES)[number];

export type TipoQuiz = 'comprobar' | 'practicar' | 'suficiencia' | 'nivelacion' | 'reto' | 'repaso';
export type EleccionNivelacion = 'claro' | 'repasar' | 'comprobar';

export type EstadoGeneracion = 'generando' | 'listo' | 'sin_cuota' | 'error';

export interface SilaboResumen {
  id: number;
  periodo: string;
  estado: EstadoGeneracion;
  tipo: string;
  temas: number;
  unidades: number;
}

export interface Emparejamiento {
  nombre_classroom: string;
  codigo: string | null;
  nombre_malla: string | null;
  silabo: SilaboResumen | null;
}

export interface CursoRegistrado {
  silabo_id: number;
  codigo: string;
  nombre: string;
  periodo: string;
  curso_classroom: string | null;
  temas: number;
  hechos: number;
}

export type EstadoTema = 'completado' | 'saltado' | 'en_curso' | 'disponible' | 'bloqueado';

export interface TemaRuta {
  id: string;
  nombre: string;
  estado: EstadoTema;
  nivel_esperado: Nivel;
  semana: string;
  visto_en_clase: boolean;
  contenido: 'completo' | 'contenido_limitado' | 'en_generacion';
  nivel_alcanzado: Nivel | null;
}

export interface UnidadRuta {
  numero: string;
  nombre: string;
  semanas: string;
  temas: TemaRuta[];
  reto: 'completo' | 'contenido_limitado' | 'en_generacion';
  reto_disponible: boolean;
}

export interface ItemNivelacion {
  id: string;
  titulo: string;
  origen: 'curso_prerrequisito' | 'competencia_previa';
  eleccion: EleccionNivelacion;
  estado: string;
}

export interface Ruta {
  silabo: {
    id: number;
    nombre: string;
    codigo: string;
    periodo: string;
    tipo: string;
    prerrequisitos: string[];
    competencias_previas: string[];
  };
  semana_actual: number | null;
  total: number;
  hechos: number;
  siguiente: { id: string; nombre: string; paso: string } | null;
  unidades: UnidadRuta[];
  nivelacion: ItemNivelacion[];
  /** Temas con conceptos por reforzar o con un repaso espaciado que ya toca. */
  repasos?: RepasoPendiente[];
}

export interface PreguntaPublica {
  id: string;
  concepto: string;
  enunciado: string;
  opciones: string[];
  verificacion: string;
  pistas?: string[];
}

export interface Contenido {
  clave: string;
  tipo: 'tema' | 'nivelacion' | 'reto';
  estado: 'completo' | 'contenido_limitado';
  paso: 'aprender' | 'comprobar' | 'practicar';
  progreso: string | null;
  nombre?: string;
  unidad?: string | null;
  cita?: string | null;
  nivel_esperado?: Nivel;
  lectura?: string | null;
  explicacion?: string;
  ejemplo?: string;
  comprobar?: PreguntaPublica[];
  practicar?: PreguntaPublica[];
  caso?: string;
  /** Conceptos por reforzar de los temas prerrequisito: se sugiere repasarlos antes (sin bloquear). */
  apoyo_previo?: { tema_id: string; nombre: string; concepto: string }[];
  preguntas?: PreguntaPublica[];
}

export interface Correccion {
  correcta: boolean;
  indice_correcto: number;
  explicacion_elegida: string;
  explicacion_correcta: string;
}

export interface Cierre {
  nivel_esperado: Nivel;
  nivel_alcanzado: Nivel;
  aciertos: number;
  total: number;
  domina: string[];
  reforzar: string[];
  repaso: 'principal' | 'secundaria' | null;
  estado: string;
  siguiente: { id: string; nombre: string } | null;
  siguiente_depende: boolean;
}

export interface EstadoSilabo {
  silabo_id: number;
  nombre: string;
  estado: EstadoGeneracion;
  /** Por qué quedó en pausa: cuota agotada, clave rechazada por Google o error. */
  motivo: 'cuota' | 'clave_invalida' | 'error' | null;
  avance: { etapa: string; listos: number; total: number } | null;
  temas: number;
}

/** Respuesta del service worker a una llamada RUTA_API o SUBIR_SILABO. */
export interface RutaApiResult {
  ok: boolean;
  status: number | null;
  data: unknown;
  error: string | null;
}

// --------------------------------------------------------------------------- aprendizaje adaptativo

export interface RepasoPendiente {
  tema_id: string;
  nombre: string;
  conceptos: string[];
  /** reforzar: conceptos fallados; espaciado: toca recordar un concepto ya recuperado. */
  motivo: 'reforzar' | 'espaciado';
}

export interface PreguntaRepaso extends PreguntaPublica {
  /** Contenido de origen (tema o material de repaso): se envía con la respuesta. */
  clave: string;
  /** Solo se repite una pregunta ya vista si no quedan nuevas de ese concepto. */
  vista: boolean;
}

export interface ConceptoRepaso {
  concepto: string;
  motivo: 'reforzar' | 'espaciado';
  /** 1: otra explicación; 2: práctica guiada; 3: ir a la causa (prerrequisitos, nivelación, lectura, consulta). */
  escalon: number;
  estado: string;
  material: { explicacion: string; ejemplo: string; nivel?: string } | null;
  generando: boolean;
  falladas: { enunciado: string; explicacion: string }[];
}

export interface PlanRepaso {
  tema: { id: string; nombre: string; nivel_esperado: Nivel; explicacion: string; ejemplo: string };
  escalon: number;
  conceptos: ConceptoRepaso[];
  preguntas: PreguntaRepaso[];
  apoyos: {
    prerrequisitos: { id: string; nombre: string }[];
    nivelacion: { id: string; titulo: string }[];
    lectura: string | null;
    cita: string | null;
  };
}

export interface CierreRepaso {
  tema: { id: string; nombre: string };
  resultados: { concepto: string; aciertos: number; total: number; recuperado: boolean; escalon: number; proximo_repaso: string | null }[];
  aciertos: number;
  total: number;
  nivel_esperado: Nivel;
  nivel_anterior: Nivel | null;
  nivel_alcanzado: Nivel;
  pendientes: string[];
}
