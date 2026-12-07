/**
 * El capítulo del catálogo que se sugiere al proponer un concepto nuevo desde el árbol (fase 1.4): el que más se repite entre las claves de las
 * partidas de donde se propone (su etapa o, sin ellas, toda la obra). Es solo una sugerencia: Control de obra la confirma o la cambia al autorizar.
 */
export function capituloSugerido(clavesDeLasPartidas: readonly (string | null | undefined)[], respaldo: readonly (string | null | undefined)[] = []): string | undefined {
  const contar = (claves: readonly (string | null | undefined)[]) => {
    const cuenta = new Map<string, number>();
    for (const c of claves) {
      const m = /^([A-Za-z]{2,6})-\d+$/.exec(String(c ?? '').trim());
      if (m?.[1]) cuenta.set(m[1].toUpperCase(), (cuenta.get(m[1].toUpperCase()) ?? 0) + 1);
    }
    return [...cuenta.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))[0]?.[0];
  };
  return contar(clavesDeLasPartidas) ?? contar(respaldo);
}
