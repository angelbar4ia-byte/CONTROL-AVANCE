/** El dibujo espera solo la primera respuesta de cada consulta: si ya falló una vez, sale con lo que hay y se completa si después llega. */
export function esperaLaPrimera(consulta: { readonly isLoading: boolean; readonly failureCount: number }): boolean {
  return consulta.isLoading && consulta.failureCount === 0;
}
