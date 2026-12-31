/**
 * De lámina a PDF, en vector y a escala exacta: jsPDF y svg2pdf.js, que se cargan solo aquí, al pedirlos (la entrada de la web no crece). La letra
 * va incrustada; el seminegro se registra como «bold» porque así lo pide svg2pdf.
 */

import url400 from './fuentes/plex-400.ttf?url';
import url600 from './fuentes/plex-600.ttf?url';
import { FAMILIA } from './estilo';
import type { LaminaArmada } from './lamina';
import { PAPELES, type Papel } from './papel';
import { documentoSvg } from './svg';

let letras: Promise<{ normal: string; bold: string }> | null = null;

async function enBase64(url: string): Promise<string> {
  const respuesta = await fetch(url);
  if (!respuesta.ok) throw new Error('No se pudo cargar la letra de las láminas');
  const bytes = new Uint8Array(await respuesta.arrayBuffer());
  let texto = '';
  for (let i = 0; i < bytes.length; i += 32768) texto += String.fromCharCode(...bytes.subarray(i, i + 32768));
  return btoa(texto);
}

export function cargarLetras(): Promise<{ normal: string; bold: string }> {
  letras ??= Promise.all([enBase64(url400), enBase64(url600)])
    .then(([normal, bold]) => ({ normal, bold }))
    .catch((error: unknown) => {
      letras = null;
      throw error;
    });
  return letras;
}

/** Las reglas `@font-face` de la vista previa: el SVG que se ve en pantalla trae su letra. */
export async function fuentesDeLaVista(): Promise<string> {
  const l = await cargarLetras();
  return (['normal', 'bold'] as const).map((p) => `@font-face{font-family:"${FAMILIA}";font-weight:${p};src:url(data:font/ttf;base64,${l[p]}) format("truetype")}`).join('');
}

/** `onAvance(hechas)` se llama después de cada lámina; entre una y otra la pantalla respira. */
export async function generarPdf(laminas: readonly LaminaArmada[], papel: Papel, onAvance?: (hechas: number) => void): Promise<ArrayBuffer> {
  const [{ jsPDF }, , l] = await Promise.all([import('jspdf'), import('svg2pdf.js'), cargarLetras()]);
  const { ancho, alto } = PAPELES[papel];
  const pdf = new jsPDF({ orientation: 'landscape', unit: 'mm', format: [ancho, alto], compress: true, putOnlyUsedFonts: true });
  pdf.addFileToVFS('plex-400.ttf', l.normal);
  pdf.addFont('plex-400.ttf', FAMILIA, 'normal');
  pdf.addFileToVFS('plex-600.ttf', l.bold);
  pdf.addFont('plex-600.ttf', FAMILIA, 'bold');
  const caja = document.createElement('div');
  caja.style.cssText = 'position:fixed;left:-99999px;top:0';
  caja.setAttribute('aria-hidden', 'true');
  document.body.append(caja);
  try {
    for (const [i, lamina] of laminas.entries()) {
      if (i > 0) pdf.addPage([ancho, alto], 'landscape');
      caja.innerHTML = documentoSvg(lamina.nodos, papel);
      await pdf.svg(caja.firstElementChild!, { x: 0, y: 0, width: ancho, height: alto });
      onAvance?.(i + 1);
      await new Promise((seguir) => setTimeout(seguir, 0));
    }
  } finally {
    caja.remove();
  }
  return pdf.output('arraybuffer');
}
