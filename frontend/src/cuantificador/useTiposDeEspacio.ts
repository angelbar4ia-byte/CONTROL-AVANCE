import { useTiposDeEspacioApiV1TiposDeEspacioGet } from '@/api/generado/espacios/espacios';

import { type TipoDelCatalogo } from './tiposDeEspacio';

/** El catálogo de tipos de espacio de la organización para los selectores; `undefined` mientras llega (los selectores usan los 13 base). */
export function useTiposDeEspacio(): readonly TipoDelCatalogo[] | undefined {
  const consulta = useTiposDeEspacioApiV1TiposDeEspacioGet({ query: { staleTime: 30_000 } });
  return consulta.data;
}
