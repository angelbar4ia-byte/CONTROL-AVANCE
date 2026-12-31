import type { Locator, Page } from '@playwright/test';

import { entrarComo, expect, llamarApi, planoQuieto, test } from '../infraestructura';

/**
 * El desagüe del mini split, de punta a punta: en una hoja con su origen de drenaje se pone un «Mini split» y su recorrido sale en PVC HD de 1/2″ (EJ-877) con lo que pasa de los 6 m que ya
 * trae su salida. La ficha del recorrido sanitario de 3/4″ dice que el catálogo no trae el tubo.
 *
 * No es un spec: lo registra `zzz-muebles-de-instalacion`, porque usa «los muebles» de toda la organización (ver `recorrido-de-lineas-principales.ts`).
 * Rango de alto de castillo reservado: 50.0 (no crea muros ni castillos).
 * Con `E2E_CAPTURAS=<carpeta>` guarda las pantallas en 1440, 720 y 390, en claro y oscuro.
 */

const CLAVES = ['ISN-01130', 'ISN-01131', 'ISN-01132', 'ISN-01133', 'ISN-02130', 'MSA-01180', 'IEC-03010', 'IEC-10140'];

interface Recorrido {
  readonly elemento_clave: string;
  readonly calculo: { readonly medido_m: number; readonly exceso_m: number; readonly conceptos: readonly { readonly concepto: { readonly clave: string } }[] };
}

const num = (n: number) => n.toLocaleString('es-MX', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

async function capturar(page: Page, que: string, mirar: Locator): Promise<void> {
  const carpeta = process.env.E2E_CAPTURAS;
  if (!carpeta) return;
  const antes = page.viewportSize()!;
  for (const ancho of [1440, 720, 390]) {
    await page.setViewportSize({ width: ancho, height: 1000 });
    for (const tema of ['claro', 'oscuro']) {
      await page.evaluate((t) => (document.documentElement.dataset.theme = t), tema);
      await mirar.scrollIntoViewIfNeeded();
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), `${que} ${ancho}`).toBeLessThanOrEqual(0);
      await page.screenshot({ path: `${carpeta}/${que}-${ancho}-${tema}.png`, animations: 'disabled' });
    }
  }
  await page.evaluate(() => (document.documentElement.dataset.theme = 'claro'));
  await page.setViewportSize(antes);
}

export function desagueDelMiniSplit(): void {
  test('el mini split trae su desagüe en PVC HD de 1/2″ y solo cuenta lo que pasa de 6 m', async ({ page, request }) => {
    const unidades = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/unidades');
    const hay = new Set((await llamarApi<{ clave: string }[]>(request, 'control', 'GET', '/conceptos')).map((c) => c.clave));
    for (const clave of CLAVES.filter((c) => !hay.has(c))) {
      await llamarApi(request, 'control', 'POST', '/conceptos', {
        tipo: 'concepto', clave, descripcion: `Concepto ${clave} del catálogo`, unidad_id: unidades.find((u) => u.clave === 'pza')!.id,
      });
    }
    const sufijo = (Date.now().toString(36) + Math.floor(Math.random() * 100)).toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `MSP-${sufijo}`.slice(0, 20),
    });
    await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/arbol/propio`);
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: `PB ${sufijo}`, archivo_url: `planos/msp-${sufijo}.dwg` });
    const zona = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre: 'Losa PB', altura_libre_m: '2.50', espesor_m: '0.14' });
    // 100 unidades = 2 m. Dos puntos en las esquinas encuadran la hoja desde el principio; el origen de drenaje va en una tercera, lejos de donde se pone el mini split.
    await llamarApi(request, 'control', 'PUT', `/planos/${plano.id}/escala`, { punto_a: [0, 0], punto_b: [100, 0], distancia_m: '2' });
    const punto = async (wkt: string) =>
      (await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: wkt, enlaces: [] })).trazo_id;
    await punto('POINT(0 0)');
    await punto('POINT(1000 700)');
    await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/origenes-de-instalacion`, { servicio: 'sanitaria', trazo_id: await punto('POINT(1000 0)'), nombre: 'Bajada' });

    await page.setViewportSize({ width: 1440, height: 1000 });
    page.on('dialog', (d) => void d.accept());
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    const lienzo = page.getByRole('img', { name: 'Plano con sus trazos' });
    await expect(lienzo).toBeVisible();
    await planoQuieto(page, lienzo);

    // Cargar (solo agrega lo que falte), validar el mini split y ponerlo de un clic.
    await llamarApi(request, 'control', 'POST', '/artefactos/muebles');
    const msp = (await llamarApi<{ id: string; clave_propuesta: string; validacion: string }[]>(request, 'control', 'GET', '/artefactos')).find((a) => a.clave_propuesta === 'MUE-MSP')!;
    if (msp.validacion !== 'validada') {
      await llamarApi(request, 'control', 'POST', '/artefactos/validaciones', { artefactos: [{ id: msp.id, clave: 'MUE-MSP' }], aceptar_avisos: true });
    }
    await page.reload();
    await expect(lienzo).toBeVisible();
    await planoQuieto(page, lienzo);
    await page.getByRole('tab', { name: 'Instalaciones' }).click();
    await page.getByTestId('paleta-de-instalaciones').getByRole('button', { name: /^\S+ Mini split$/ }).click();
    const caja = (await lienzo.boundingBox())!;
    await page.mouse.click(caja.x + caja.width * 0.35, caja.y + caja.height * 0.6);
    await page.keyboard.press('Escape');

    const sanitario = async () =>
      (await llamarApi<{ instalaciones: Recorrido[] }>(request, 'control', 'GET', `/zonas-de-losa/${zona.id}/instalaciones-hidrosanitarias/calculo`)).instalaciones.filter(
        (i) => i.elemento_clave === 'REC-SAN',
      );
    await expect.poll(async () => (await sanitario()).length, { timeout: 30_000 }).toBe(1);
    const [{ calculo }] = (await sanitario()) as [Recorrido];
    expect(calculo.medido_m).toBeGreaterThan(6);
    expect(calculo.exceso_m).toBeCloseTo(calculo.medido_m - 6, 6);
    expect(calculo.conceptos[0]!.concepto.clave).toBe('EJ-877');
    await capturar(page, '1-mini-split-puesto', lienzo);

    // En la losa: el recorrido en 1/2″, con su exceso y su concepto.
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    const zonaEl = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: 'Losa PB' });
    await zonaEl.getByRole('button', { name: 'Instalación hidrosanitaria de Losa PB' }).click();
    const panel = zonaEl.getByTestId('instalaciones-hidrosanitarias-de-la-zona');
    const fila = panel.locator('[data-elemento="REC-SAN"]');
    await expect(fila.getByTestId('recorrido-resumen')).toContainText(`conectadas 6.00 m = exceso ${num(calculo.exceso_m)} ml`);
    await expect(fila.getByLabel(/^Diámetro de/)).toHaveValue('1/2');
    await expect(fila.getByText(/^EJ-877/)).toBeVisible();
    await capturar(page, '2-recorrido-en-la-losa', fila);

    // La ficha del recorrido sanitario: en 3/4″ dice que falta el tubo.
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Elementos/ }).click();
    const biblioteca = page.getByRole('tabpanel', { name: /Elementos/ }).getByRole('navigation', { name: 'Biblioteca de elementos' });
    await biblioteca.getByRole('button', { name: 'Expandir todo' }).click();
    await biblioteca.getByRole('button', { name: /^REC-SAN\b/ }).click();
    const ficha = page.getByRole('region', { name: 'Elementos', exact: true }).getByRole('article', { name: /REC-SAN/ });
    await expect(ficha.getByText('EJ-873…EJ-878 · ml · propuestos')).toBeVisible();
    await ficha.getByLabel('Diámetro del recorrido').selectOption('1/2');
    await expect(ficha.locator('[data-insumo="HID-00061"]')).toBeVisible();
    await ficha.getByLabel('Diámetro del recorrido').selectOption('3/4');
    await expect(ficha.getByTestId('instalacion-sin-insumo')).toBeVisible();
    await expect(ficha.locator('[data-concepto="EJ-878"]')).toContainText('falta darlo de alta');
    await capturar(page, '3-ficha-de-tres-cuartos', ficha.getByRole('region', { name: 'Insumos de la instalación' }));
  });
}
