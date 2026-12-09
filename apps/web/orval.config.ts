import { defineConfig } from 'orval';

// Genera el cliente tipado desde el OpenAPI del backend. Mientras no se use,
// la capa manual de src/api/*.ts cumple el mismo contrato (docs/03-api.md).
// Uso: npm run api:generate -w @erp/web   (requiere apps/api/openapi.json)
export default defineConfig({
  erp: {
    input: '../api/openapi.json',
    output: {
      mode: 'tags-split',
      target: 'src/api/generated/endpoints.ts',
      schemas: 'src/api/generated/model',
      client: 'react-query',
      override: {
        mutator: { path: 'src/api/http.ts', name: 'orvalMutator' },
      },
    },
  },
});
