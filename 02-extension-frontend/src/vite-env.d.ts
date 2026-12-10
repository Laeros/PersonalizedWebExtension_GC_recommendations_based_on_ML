/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string;
  /** Contacto que se muestra en el consentimiento informado del piloto (opcional). */
  readonly VITE_CONTACTO_INVESTIGADOR?: string;
  /** ID de cliente OAuth de Google para iniciar sesión (vacío = modo demo, sin inicio de sesión con Google). */
  readonly VITE_GOOGLE_CLIENT_ID?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
