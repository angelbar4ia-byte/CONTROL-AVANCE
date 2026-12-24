/** Exportar a CSV: el mismo formato para todas las pantallas. */

type Valor = string | number | null | undefined;

/** Una celda de CSV. Lo que Excel leería como fórmula se neutraliza con un apóstrofo. */
function celda(valor: Valor): string {
  if (valor === null || valor === undefined) return '';
  if (typeof valor === 'number') return String(valor);
  const texto = /^[=+\-@\t\r]/.test(valor) ? `'${valor}` : valor;
  return /[",\n\r]/.test(texto) ? `"${texto.replace(/"/g, '""')}"` : texto;
}

export function aCsv(encabezado: readonly string[], renglones: readonly (readonly Valor[])[]): string {
  const lineas = [encabezado, ...renglones].map((renglon) => renglon.map(celda).join(','));
  // El BOM es para que Excel lea los acentos.
  return `\uFEFF${lineas.join('\r\n')}\r\n`;
}

export function descargarCsv(nombre: string, csv: string): void {
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
  const enlace = document.createElement('a');
  enlace.href = url;
  enlace.download = nombre;
  enlace.click();
  URL.revokeObjectURL(url);
}
