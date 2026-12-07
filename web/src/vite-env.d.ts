/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** API base URL, e.g. https://bus.example.com/api. Default: /api (same origin). */
  readonly VITE_API_BASE_URL?: string;
  /** Older name for VITE_API_BASE_URL, still honoured. */
  readonly VITE_API_BASE?: string;
}
