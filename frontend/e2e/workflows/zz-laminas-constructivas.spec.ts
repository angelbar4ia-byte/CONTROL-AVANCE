import { readFile } from 'node:fs/promises';

import type { APIRequestContext, Locator, Page } from '@playwright/test';
import { getDocument } from 'pdfjs-dist/legacy/build/pdf.mjs';

import { altoPropio, calibrarUnoAUno, crearArtefactoAutorizado, entrarComo, expect, llamarApi, medidasPropias, test } from '../infraestructura';

/**
 * Las láminas constructivas, de punta a punta: una casa de 8 × 11 m con su artefacto confinado, vanos y cuartos; se abre la ventana, se corrige un eje, se
 * descarga el PDF y se revisa con pdf.js (hojas, tamaño, clave, escala y que 8.00 m midan 160.0 mm a 1:50).
 *
 * Rango de alto de castillo reservado: 49.0.
 * Con `E2E_CAPTURAS=<carpeta>` guarda las pantallas en 1440, 720 y 390, en claro y oscuro, y el PDF.
 */

interface Variante {
  /** Los muros interiores son otro artefacto del mismo material, con su propio castillo. */
  readonly dosTipos?: boolean;
  /** Muros sin castillos ni cadenas, y sin cuartos confirmados. */
  readonly pelada?: boolean;
}

async function confirmarCuartos(request: APIRequestContext, planoId: string) {
  const vista = await llamarApi<{ recintos: { firma: string; centroide: [number, number] }[] }>(request, 'control', 'GET', `/planos/${planoId}/recintos?version_plano=1`);
  const cuartos: [string, number, number][] = [['Recámara 1', 1.7, 1.8], ['Baño', 4, 1.8], ['Recámara 2', 6.3, 1.8], ['Cocina', 1.5, 5.3], ['Patio de servicio', 1.5, 9], ['Estancia y comedor', 5.5, 7.3]];
  for (const [i, r] of vista.recintos.entries()) {
    const [x, y] = r.centroide;
    const cerca = [...cuartos].sort((a, b) => Math.hypot(a[1] - x, a[2] - y) - Math.hypot(b[1] - x, b[2] - y))[0];
    await llamarApi(request, 'control', 'POST', `/planos/${planoId}/recintos/confirmar`, { firma: r.firma, nombre: cerca?.[0] ?? `Cuarto ${i + 1}` });
  }
}

async function prepararCasa(request: APIRequestContext, v: Variante = {}) {
  const sufijo = (Date.now().toString(36) + Math.floor(Math.random() * 100)).toUpperCase();
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
  await llamarApi(request, 'control', 'POST', '/semilla-de-confinado');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
    clave: `LAM-${sufijo}`.slice(0, 20),
  });
  await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/arbol/propio`);
  const [base] = await llamarApi<{ nivel_id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  const nivel = await llamarApi<{ id: string }>(request, 'control', 'PUT', `/obras/${obra.id}/niveles/${base!.nivel_id}`, { tipo: 'planta', cota_piso_m: '0', espesor_losa_m: '0.12' });
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: `Planta baja ${sufijo}`, archivo_url: `planos/lam-${sufijo}.dwg` });
  await llamarApi(request, 'control', 'PUT', `/planos/${plano.id}/nivel`, { nivel_de_obra_id: nivel.id });
  await calibrarUnoAUno(request, plano.id);

  const { a: ancho, b: extraAlto } = medidasPropias();
  const castillo = `K-${sufijo.slice(-6)}`;
  const cadena = `CE-${sufijo.slice(-6)}`;
  const elemento = (cuerpo: Record<string, unknown>) => llamarApi(request, 'control', 'POST', '/elementos-parametricos', cuerpo);
  await elemento({ clave: castillo, nombre: `Castillo ${castillo}`, tipo: 'castillo', parametros: { largo: 0.15, ancho: 0.15, alto: altoPropio(49) } });
  await elemento({ clave: cadena, nombre: `Cadena ${cadena}`, tipo: 'lineal', categoria: 'cadenas', subcategoria: 'intermedia', parametros: { ancho, alto: 0.2 + extraAlto } });
  const artefacto = (nombre: string, clave: string, material: string, elementos: unknown[]) =>
    crearArtefactoAutorizado<{ id: string }>(request, {
      nombre: `${nombre} ${sufijo}`, clave: clave.slice(0, 40), tipo: v.pelada ? 'tabique' : 'confinado', material, ubicacion: 'interior',
      partes: [{ nombre: 'Cuerpo', desde_m: '0', hasta_m: '2.7', rol: 'cuerpo' }], elementos,
    });
  const plantilla = await artefacto(
    'Tabique rojo recocido con castillos', `LAM-${sufijo}`, 'tabique_rojo',
    v.pelada ? [] : [{ ref: castillo, regla: 'separacion', sep_m: '3' }, { ref: cadena, posicion: 'intermedia', z_m: '2.30' }],
  );
  let interior = plantilla;
  if (v.dosTipos) {
    const otro = `KB-${sufijo.slice(-6)}`;
    await elemento({ clave: otro, nombre: `Castillo ${otro}`, tipo: 'castillo', parametros: { largo: 0.15, ancho: 0.2, alto: altoPropio(49) } });
    interior = await artefacto('Tabique rojo divisorio', `LAMB-${sufijo}`, 'tabique_rojo', [{ ref: otro, regla: 'separacion', sep_m: '3' }]);
  }
  await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre: 'Losa', altura_libre_m: '2.70', espesor_m: '0.12' });

  const muro = async (a: [number, number], b: [number, number], de = plantilla) =>
    (
      await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/red-de-muros/tramos`, {
        version_plano: 1, desde: { x: a[0], y: a[1] }, hasta: { x: b[0], y: b[1] }, grosor_m: '0.15', alineacion: 'centro', muro_plantilla_id: de.id, enlaces: [],
      })
    ).trazo_id;
  const fachada = [await muro([0, 0], [8, 0]), await muro([8, 0], [8, 11]), await muro([8, 11], [0, 11]), await muro([0, 11], [0, 0])];
  await muro([0, 3.6], [3.4, 3.6], interior);
  await muro([4.6, 3.6], [8, 3.6], interior);
  const b1 = await muro([3.4, 0], [3.4, 3.6], interior);
  await muro([4.6, 0], [4.6, 3.6], interior);
  await muro([0, 7], [3, 7], interior);
  await muro([3, 3.6], [3, 11], interior);

  const vano = async (trazo: string, tipo: string, clave: string, anchoM: string, altoM: string, posicion: string, antepecho = '0') => {
    // La versión la crea el propio vano con su clave: `POST /vanos-version` reparte claves provisionales que chocan si otra prueba da otra a la vez.
    await llamarApi(request, 'control', 'POST', `/trazos/${trazo}/vanos`, {
      clave: `${clave}-${sufijo.slice(-6)}`, tipo, ancho_m: anchoM, alto_m: altoM, antepecho_m: antepecho, posicion_m: posicion,
    });
  };
  await vano(fachada[0]!, 'ventana', 'VR', '1.5', '1.2', '0.95', '0.9');
  await vano(fachada[0]!, 'ventana', 'VB', '0.6', '0.6', '3.7', '1.5');
  await vano(fachada[0]!, 'ventana', 'VR2', '1.5', '1.2', '5.75', '0.9');
  await vano(fachada[2]!, 'puerta', 'PP', '0.95', '2.4', '3.6');
  await vano(b1, 'puerta', 'PR', '0.8', '2.1', '2.6');

  if (!v.pelada) await confirmarCuartos(request, plano.id);
  return { obraId: obra.id, planoId: plano.id, castillo };
}

/** Los textos de cada hoja del PDF con su lugar, en milímetros. */
async function leerPdf(ruta: string) {
  const pdf = await getDocument({ data: new Uint8Array(await readFile(ruta)) }).promise;
  const hojas: { ancho: number; alto: number; textos: { texto: string; x: number; y: number }[] }[] = [];
  const mm = (puntos: number) => (puntos * 25.4) / 72;
  for (let i = 1; i <= pdf.numPages; i += 1) {
    const hoja = await pdf.getPage(i);
    const [, , ancho, alto] = hoja.view as [number, number, number, number];
    const contenido = await hoja.getTextContent();
    const textos = contenido.items.flatMap((t) => ('str' in t && t.str.trim() ? [{ texto: t.str, x: mm(t.transform[4] + t.width / 2), y: mm(t.transform[5]) }] : []));
    hojas.push({ ancho: mm(ancho), alto: mm(alto), textos });
  }
  return hojas;
}

async function capturar(page: Page, que: string, mirar?: Locator): Promise<void> {
  const carpeta = process.env.E2E_CAPTURAS;
  if (!carpeta) return;
  const antes = page.viewportSize()!;
  for (const ancho of [1440, 720, 390]) {
    await page.setViewportSize({ width: ancho, height: 1000 });
    for (const tema of ['claro', 'oscuro']) {
      await page.evaluate((t) => (document.documentElement.dataset.theme = t), tema);
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), `${que} ${ancho}`).toBeLessThanOrEqual(0);
      await mirar?.scrollIntoViewIfNeeded();
      await page.screenshot({ path: `${carpeta}/${que}-${ancho}-${tema}.png`, animations: 'disabled' });
    }
  }
  await page.evaluate(() => (document.documentElement.dataset.theme = 'claro'));
  await page.setViewportSize(antes);
}

test.use({ deviceScaleFactor: 2 });

test.describe('Cuantificador · láminas constructivas', () => {
  test.setTimeout(120_000);

  test('se corrige un eje y el PDF sale en doble carta, a 1:50 y con su clave', async ({ page, request }) => {
    const casa = await prepararCasa(request);
    await page.setViewportSize({ width: 1440, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${casa.obraId}&plano=${casa.planoId}`);
    // Con los muros y los vanos apagados en «Mostrar», las láminas salen completas igual.
    await page.getByRole('button', { name: 'Mostrar', exact: true }).click();
    for (const clase of ['Muros', 'Vanos']) await page.getByRole('button', { name: clase, exact: true }).click();
    await page.getByRole('button', { name: 'Láminas', exact: true }).click();
    const ventana = page.getByRole('dialog', { name: 'Láminas' });
    const previa = ventana.getByLabel(/^Vista previa de ALB-\d+/).first();
    await expect(previa.locator('svg')).toBeVisible();
    await expect(previa.locator('svg')).toContainText('Ejes propuestos');
    await expect(ventana.getByRole('option', { name: 'Automática (1:50)' })).toHaveCount(1);
    await capturar(page, '1-ventana');
    await capturar(page, '2-vista', previa);
    await capturar(page, '3-vanos', ventana.getByLabel(/^Vista previa de VAN-\d+/).first());

    // El eje A pasa a llamarse Z: se guarda y deja de ser propuesto.
    await ventana.getByLabel('Rótulo del eje A', { exact: true }).fill('Z');
    await ventana.getByRole('button', { name: 'Guardar ejes' }).click();
    await expect(ventana.getByText('Ejes guardados.')).toBeVisible();
    await expect(previa.locator('svg')).not.toContainText('Ejes propuestos');
    const guardado = await llamarApi<{ ejes: { rotulo: string }[]; ejes_propuestos: boolean }>(request, 'control', 'GET', `/planos/${casa.planoId}/laminas`);
    expect(guardado.ejes_propuestos).toBe(false);
    expect(guardado.ejes.map((e) => e.rotulo)).toContain('Z');

    await ventana.getByLabel('Con cantidades').check();
    await expect(previa.locator('svg')).toContainText('pzas');
    const [descarga] = await Promise.all([page.waitForEvent('download'), ventana.getByRole('button', { name: 'Descargar PDF' }).click()]);
    const ruta = process.env.E2E_CAPTURAS ? `${process.env.E2E_CAPTURAS}/${descarga.suggestedFilename()}` : test.info().outputPath(descarga.suggestedFilename());
    await descarga.saveAs(ruta);

    const hojas = await leerPdf(ruta);
    expect(hojas.length).toBeGreaterThanOrEqual(1);
    for (const h of hojas) {
      expect(h.ancho).toBeCloseTo(431.8, 1);
      expect(h.alto).toBeCloseTo(279.4, 1);
      expect(h.textos.map((t) => t.texto)).toEqual(expect.arrayContaining(['BORRADOR', 'No construir con esta lámina']));
      expect(h.textos.some((t) => /^(ALB|VAN)-\d{2}$/.test(t.texto))).toBe(true);
      // La de albañilería sale a 1:50; la de puertas y ventanas, a la escala más grande en que cabe en una hoja.
      const esVan = h.textos.some((t) => /^VAN-\d{2}$/.test(t.texto));
      expect(h.textos.some((t) => (esVan ? ['1:25', '1:50'] : ['1:50']).includes(t.texto))).toBe(true);
    }
    // La de puertas y ventanas: cada clave con su vista de frente, dónde va y su área, con las medidas a la escala.
    const van = hojas.filter((h) => h.textos.some((t) => /^VAN-\d{2}$/.test(t.texto))).flatMap((h) => h.textos.map((t) => t.texto));
    expect(van).toEqual(expect.arrayContaining(['PUERTAS, VENTANAS Y CANCELES', 'DÓNDE VA CADA UNO', 'Lista de piezas', '1.50', '1.20', '0.90']));
    for (const clave of ['PP', 'PR', 'VR', 'VB', 'VR2']) expect(van.filter((t) => t.startsWith(`${clave}-`)).length).toBeGreaterThanOrEqual(3);
    expect(van.join(' ')).toContain('al exterior');
    // Los globos de los ejes Z (antes A) y el último vertical están a 8.00 m: 160.0 mm en el papel a 1:50.
    const primera = hojas[0]!.textos;
    const arriba = Math.max(...primera.filter((t) => t.texto === 'Z').map((t) => t.y));
    const letras = primera.filter((t) => /^[A-HJ-NP-Z]$/.test(t.texto) && Math.abs(t.y - arriba) < 0.5);
    const xs = letras.map((t) => t.x);
    expect(Math.max(...xs) - Math.min(...xs)).toBeCloseTo(160, 0);
    expect(primera.map((t) => t.texto)).toContain('8.00');
  });

  for (const [nombre, variante] of [['dos-tipos', { dosTipos: true }], ['sin-castillos', { pelada: true }]] as const) {
    test(`una casa ${nombre} sale en su PDF`, async ({ page, request }) => {
      const casa = await prepararCasa(request, variante);
      await page.setViewportSize({ width: 1440, height: 1000 });
      await entrarComo(page, 'control');
      await page.goto(`/cuantificador?obra=${casa.obraId}&plano=${casa.planoId}`);
      await page.getByRole('button', { name: 'Láminas', exact: true }).click();
      const ventana = page.getByRole('dialog', { name: 'Láminas' });
      await expect(ventana.getByLabel(/^Vista previa de ALB-\d+/).first().locator('svg')).toBeVisible();
      await ventana.getByLabel('Con cantidades').check();
      const [descarga] = await Promise.all([page.waitForEvent('download'), ventana.getByRole('button', { name: 'Descargar PDF' }).click()]);
      const ruta = process.env.E2E_CAPTURAS ? `${process.env.E2E_CAPTURAS}/${nombre}.pdf` : test.info().outputPath(`${nombre}.pdf`);
      await descarga.saveAs(ruta);
      const textos = (await leerPdf(ruta)).flatMap((h) => h.textos.map((t) => t.texto));
      expect(textos).toContain('1:50');
      if (nombre === 'dos-tipos') expect(textos).toEqual(expect.arrayContaining(['M-1', 'M-2']));
      else expect(textos.join(' ')).toContain('No hay castillos ni cadenas en esta hoja.');
    });
  }
});
