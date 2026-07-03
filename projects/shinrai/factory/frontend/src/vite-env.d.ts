/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_FACTORY_API_URL?: string;
  readonly VITE_DIMDRAFT_API_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
