import { defineConfig } from 'orval';

// Genera el cliente tipado (funciones + modelos) desde el OpenAPI del backend.
// Uso: npm run api:generate   (requiere apps/api/openapi.json). La salida se versiona.
export default defineConfig({
  erp: {
    input: '../api/openapi.json',
    output: {
      mode: 'tags-split',
      target: 'src/api/generated/endpoints.ts',
      schemas: 'src/api/generated/model',
      client: 'axios-functions',
      clean: true,
      override: {
        mutator: { path: 'src/api/http.ts', name: 'orvalMutator' },
      },
    },
  },
});
