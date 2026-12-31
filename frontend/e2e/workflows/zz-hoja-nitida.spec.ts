import type { APIRequestContext, Page } from '@playwright/test';

import { calibrarUnoAUno, entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * La hoja de un PDF se ve nítida al acercar:
 *
 *  1. En la hoja completa no se dibuja nada encima de la imagen base.
 *  2. Al acercar aparece el detalle, con al menos un píxel por píxel de pantalla, y cae donde la base.
 *  3. Al mover se reemplaza sin quedarse en blanco; un trazo encima se elige igual.
 *  4. Girada y en espejo cae en su lugar.
 *  5. Al cambiar de hoja se libera; una hoja en imagen nunca lo pide.
 *  6. Donde el aparato no pinta la hoja entera (iPhone y iPad con iOS 17 o anterior), la base es más chica y
 *     mide lo mismo en unidades del plano.
 */

// Hoja de 2600×1700 puntos (5200×3400 unidades de plano: 17.7 millones de píxeles, más de lo que pinta un iPad viejo).
// Dos cuadros negros: el marcador, con centro en (2600, 1700) del plano, y otro más chico a su derecha y abajo.
// Y un peine de líneas verticales finísimas (un píxel en el detalle) de x = 2628 a 2646 del plano.
const MARCADOR: [number, number] = [2600, 1700];
const SEGUNDO: [number, number] = [2660, 1730];
const PEINE = Array.from({ length: 8 }, (_, i) => `${1314 + i * 1.3} 830 m ${1314 + i * 1.3} 870 l S`);
const CONTENIDO = ['0 g', '1292 842 16 16 re f', '1327 832 6 6 re f', '0.25 w', '100 100 m 2500 1600 l S', '0 w', '0 G', ...PEINE].join('\n');
const PDF = [
  '%PDF-1.4',
  '1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj',
  '2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj',
  '3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 2600 1700]/Contents 4 0 R>>endobj',
  `4 0 obj<</Length ${CONTENIDO.length}>>stream`,
  CONTENIDO,
  'endstream endobj',
  'trailer<</Root 1 0 R/Size 5>>',
  '%%EOF',
].join('\n');

// Un PNG de 1×1.
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8/5+hHgAHggJ/PchI7wAAAABJRU5ErkJggg==', 'base64');

async function obraConPlanos(request: APIRequestContext) {
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    clave: `HN-${Date.now().toString(36).toUpperCase()}${Math.floor(Math.random() * 1296).toString(36).toUpperCase()}`,
  });
  const plano = async (nombre: string, archivo_url: string) => {
    const p = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre, archivo_url });
    await calibrarUnoAUno(request, p.id);
    return p.id;
  };
  return { obra: obra.id, pdf: await plano('Hoja en PDF', 'e2e/nitida.pdf'), imagen: await plano('Hoja en imagen', 'e2e/nitida.png') };
}

async function abrir(page: Page, obra: string, plano: string) {
  await page.route('**/api/v1/planos/*/archivo', (ruta) => {
    const archivo = ruta.request().url().includes(plano) ? 'hoja.pdf' : 'hoja.png';
    return ruta.fulfill({ json: { url: `http://127.0.0.1:5173/__e2e/${archivo}`, expira_en_segundos: 900, expira_en: new Date(Date.now() + 900_000).toISOString() } });
  });
  await page.route('**/__e2e/hoja.pdf', (ruta) => ruta.fulfill({ contentType: 'application/pdf', body: PDF }));
  await page.route('**/__e2e/hoja.png', (ruta) => ruta.fulfill({ contentType: 'image/png', body: PNG }));
  await entrarComo(page, 'control');
  await page.goto(`/cuantificador?obra=${obra}&plano=${plano}`);
  await expect(visor(page)).toHaveAttribute('data-encuadre', 'listo', { timeout: 60_000 });
}

const visor = (page: Page) => page.getByRole('img', { name: 'Plano con sus trazos' });
const detalle = (page: Page) => page.getByTestId('detalle-de-la-hoja');

/** Dónde está en la pantalla un punto del plano, con el giro y el espejo puestos. */
const enPantalla = (page: Page, p: [number, number]) =>
  page.getByTestId('plano-girado').evaluate((g, [x, y]) => {
    const q = new DOMPoint(x, y).matrixTransform((g as SVGGElement).getScreenCTM()!);
    return { x: q.x, y: q.y };
  }, p);

/** Acerca con la rueda sobre un punto del plano hasta que la pantalla pida `meta` píxeles por unidad. */
async function acercar(page: Page, punto: [number, number], meta = 3) {
  const donde = await enPantalla(page, punto);
  await page.mouse.move(donde.x, donde.y);
  const porUnidad = () => page.getByTestId('plano-girado').evaluate((g) => {
    const m = (g as SVGGElement).getScreenCTM()!;
    return Math.hypot(m.a, m.b);
  });
  for (let i = 0; i < 90 && (await porUnidad()) < meta; i++) {
    const antes = await porUnidad();
    await page.mouse.wheel(0, -120);
    await expect.poll(porUnidad).toBeGreaterThan(antes);
  }
}

/** Píxeles del detalle por píxel de pantalla, de lado (por área: girada, el ancho de la imagen es el alto en pantalla). */
const nitidez = (page: Page) =>
  detalle(page).last().evaluate(async (el) => {
    const img = new Image();
    img.src = el.getAttribute('href')!;
    await img.decode();
    const r = el.getBoundingClientRect();
    return Math.sqrt((img.naturalWidth * img.naturalHeight) / (r.width * r.height)) / window.devicePixelRatio;
  });

/** Qué tan oscuro (0 blanco, 1 negro) se ve cada punto del plano en la pantalla. */
async function oscuridad(page: Page, puntos: [number, number][]): Promise<number[]> {
  const enVista = await Promise.all(puntos.map((p) => enPantalla(page, p)));
  const foto = (await page.screenshot({ scale: 'css' })).toString('base64');
  return page.evaluate(async ({ foto, enVista }) => {
    const img = new Image();
    img.src = `data:image/png;base64,${foto}`;
    await img.decode();
    const lienzo = document.createElement('canvas');
    lienzo.width = img.width;
    lienzo.height = img.height;
    const c = lienzo.getContext('2d')!;
    c.drawImage(img, 0, 0);
    return enVista.map((p) => 1 - c.getImageData(Math.round(p.x), Math.round(p.y), 1, 1).data[0]! / 255);
  }, { foto, enVista });
}

/** El detalle empieza y termina en píxeles enteros de la pantalla: si no, el navegador lo remuestrea. */
async function alineadoConLaPantalla(page: Page) {
  await expect
    .poll(() =>
      detalle(page).last().evaluate((el) => {
        const m = (el as SVGImageElement).getScreenCTM()!;
        const [x, y, w, h] = ['x', 'y', 'width', 'height'].map((a) => Number(el.getAttribute(a)));
        const sueltos = [new DOMPoint(x, y), new DOMPoint(x! + w!, y! + h!)].flatMap((p) => {
          const q = p.matrixTransform(m);
          return [q.x, q.y].map((v) => Math.abs(v * window.devicePixelRatio - Math.round(v * window.devicePixelRatio)));
        });
        return Math.max(...sueltos);
      }),
    )
    .toBeLessThan(0.02);
}

/**
 * A lo largo del renglón que cruza el peine: cuánto se aparta la pantalla de la imagen del detalle, píxel
 * por píxel, y qué tan oscura es la línea más oscura (0 negro). Con medio píxel de corrimiento el
 * navegador remuestrea: la pantalla deja de ser la imagen y las líneas salen grises.
 */
async function peine(page: Page): Promise<{ diferencia: number; masOscuro: number }> {
  const [a, b] = [await enPantalla(page, [2625, 1700]), await enPantalla(page, [2649, 1700])];
  const foto = (await page.screenshot({ scale: 'css' })).toString('base64');
  return detalle(page).last().evaluate(async (el, { foto, a, b }) => {
    const leer = async (src: string) => {
      const img = new Image();
      img.src = src;
      await img.decode();
      const lienzo = document.createElement('canvas');
      lienzo.width = img.width;
      lienzo.height = img.height;
      const c = lienzo.getContext('2d')!;
      c.drawImage(img, 0, 0);
      return c;
    };
    const pantalla = await leer(`data:image/png;base64,${foto}`);
    const dibujo = await leer(el.getAttribute('href')!);
    const aLaImagen = (el as SVGImageElement).getScreenCTM()!.inverse();
    const n = (atributo: string) => Number(el.getAttribute(atributo));
    const escala = n('data-escala');
    const pasos = Math.ceil(Math.hypot(b.x - a.x, b.y - a.y));
    let diferencia = 0;
    let masOscuro = 255;
    for (let i = 0; i <= pasos; i++) {
      const x = Math.floor(a.x + ((b.x - a.x) * i) / pasos);
      const y = Math.floor(a.y + ((b.y - a.y) * i) / pasos);
      const visto = pantalla.getImageData(x, y, 1, 1).data[0]!;
      const q = new DOMPoint(x + 0.5, y + 0.5).matrixTransform(aLaImagen);
      const dibujado = dibujo.getImageData(Math.floor((q.x - n('x')) * escala), Math.floor((q.y - n('y')) * escala), 1, 1).data[0]!;
      diferencia = Math.max(diferencia, Math.abs(visto - dibujado));
      masOscuro = Math.min(masOscuro, visto);
    }
    return { diferencia, masOscuro };
  }, { foto, a, b });
}

/** Las líneas finas del detalle llegan a la pantalla tal como se dibujaron. */
async function lineasSinRemuestrear(page: Page) {
  await expect.poll(async () => (await peine(page)).diferencia).toBeLessThan(8);
  expect((await peine(page)).masOscuro).toBeLessThan(128);
}

/** El marcador y el cuadro chico caen donde el plano dice, y a sus lados hay hoja en blanco. */
async function cadaCuadroEnSuLugar(page: Page) {
  const [a, b, fueraA, fueraB, enEspejo] = await oscuridad(page, [
    [MARCADOR[0] + 12, MARCADOR[1] + 12],
    SEGUNDO,
    [MARCADOR[0] + 22, MARCADOR[1]],
    [SEGUNDO[0] + 12, SEGUNDO[1]],
    [MARCADOR[0] - (SEGUNDO[0] - MARCADOR[0]), SEGUNDO[1]],
  ]);
  expect(a).toBeGreaterThan(0.3);
  expect(b).toBeGreaterThan(0.3);
  expect([fueraA, fueraB, enEspejo].every((v) => v! < 0.1)).toBe(true);
}

test.describe('Cuantificador · hoja nítida al acercar', () => {
  test.setTimeout(150_000);

  test('en la hoja completa no hay detalle; al acercar aparece, se reemplaza sin parpadear y no estorba', async ({ page, request }) => {
    const { obra, pdf, imagen } = await obraConPlanos(request);
    // Un trazo que cruza la zona a la que se acerca, para elegirlo encima del detalle.
    await llamarApi(request, 'control', 'POST', `/planos/${pdf}/trazos`, {
      version_plano: 1,
      fuente: 'pdf',
      enlaces: [],
      geometria_wkt: 'LINESTRING(2550 1660, 2650 1660)',
    });
    await page.addInitScript(() => {
      const liberadas: string[] = [];
      Object.assign(window, { __liberadas: liberadas });
      const original = URL.revokeObjectURL.bind(URL);
      URL.revokeObjectURL = (url: string) => {
        liberadas.push(url);
        original(url);
      };
    });
    await abrir(page, obra, pdf);
    await expect(visor(page).locator('image')).toHaveCount(1);
    await page.waitForTimeout(600);
    await expect(detalle(page)).toHaveCount(0);

    await acercar(page, MARCADOR);
    await expect(detalle(page)).toHaveCount(1);
    await expect.poll(() => nitidez(page)).toBeGreaterThanOrEqual(0.99);
    await expect(detalle(page)).toHaveAttribute('pointer-events', 'none');
    await cadaCuadroEnSuLugar(page);
    await alineadoConLaPantalla(page);
    await lineasSinRemuestrear(page);

    // El trazo encima del detalle se elige como siempre.
    const sobreElTrazo = await enPantalla(page, [2580, 1660]);
    await page.mouse.click(sobreElTrazo.x, sobreElTrazo.y);
    await expect(page.locator('.visor__trazo.is-selected')).toHaveCount(1);

    // Al mover: el anterior se queda hasta que llega el nuevo.
    const primero = await detalle(page).getAttribute('href');
    await page.evaluate(() => {
      const contar = () => document.querySelectorAll('[data-testid="detalle-de-la-hoja"]').length;
      const w = window as unknown as { __minimo: number };
      w.__minimo = contar();
      new MutationObserver(() => (w.__minimo = Math.min(w.__minimo, contar()))).observe(document.querySelector('svg.visor')!, { childList: true, subtree: true });
    });
    await page.keyboard.press('h');
    const centro = await enPantalla(page, MARCADOR);
    await page.mouse.move(centro.x, centro.y);
    await page.mouse.down();
    await page.mouse.move(centro.x - 120, centro.y - 60, { steps: 8 });
    // Con el botón abajo se sigue esperando.
    await page.waitForTimeout(500);
    expect(await detalle(page).getAttribute('href')).toBe(primero);
    await page.mouse.up();
    await expect.poll(async () => detalle(page).last().getAttribute('href')).not.toBe(primero);
    await expect(detalle(page)).toHaveCount(1);
    expect(await page.evaluate(() => (window as unknown as { __minimo: number }).__minimo)).toBeGreaterThanOrEqual(1);
    await cadaCuadroEnSuLugar(page);

    // Al cambiar de hoja se sueltan las imágenes; la hoja en imagen nunca pide detalle.
    const ultimo = (await detalle(page).getAttribute('href'))!;
    const base = (await visor(page).locator('image').first().getAttribute('href'))!;
    await page.getByLabel('Plano', { exact: true }).selectOption(imagen);
    await expect(visor(page).locator('image')).toHaveAttribute('href', /hoja\.png/);
    await expect.poll(() => page.evaluate(() => (window as unknown as { __liberadas: string[] }).__liberadas)).toEqual(expect.arrayContaining([primero!, ultimo, base]));
    await expect(visor(page)).toHaveAttribute('data-encuadre', 'listo');
    const caja = (await visor(page).boundingBox())!;
    await page.mouse.move(caja.x + caja.width / 2, caja.y + caja.height / 2);
    for (let i = 0; i < 60; i++) await page.mouse.wheel(0, -120);
    await page.waitForTimeout(800);
    await expect(detalle(page)).toHaveCount(0);
  });

  test('girada y en espejo el detalle cae en su lugar, y al volver a la hoja completa se quita', async ({ page, request }) => {
    const { obra, pdf } = await obraConPlanos(request);
    await abrir(page, obra, pdf);

    for (const boton of ['Girar el plano a la derecha', 'Voltear el plano de izquierda a derecha']) {
      const antes = await page.getByTestId('plano-girado').getAttribute('transform');
      await page.getByRole('button', { name: boton }).click();
      await expect(page.getByTestId('plano-girado')).not.toHaveAttribute('transform', antes ?? '');
      // La vista vuelve a la hoja completa: ahí no queda detalle.
      await expect(detalle(page)).toHaveCount(0);
      await acercar(page, MARCADOR);
      await expect(detalle(page)).toHaveCount(1);
      await expect.poll(() => nitidez(page)).toBeGreaterThanOrEqual(0.99);
      await cadaCuadroEnSuLugar(page);
      await alineadoConLaPantalla(page);
      await lineasSinRemuestrear(page);
    }
    await expect(page.getByTestId('plano-girado')).toHaveAttribute('data-rotacion', '90');
    await expect(page.getByTestId('plano-girado')).toHaveAttribute('data-volteo', 'h');
  });

  test('donde el lienzo grande no pinta, la base es más chica, mide lo mismo y el detalle entra antes', async ({ page, request }) => {
    const { obra, pdf } = await obraConPlanos(request);
    // Como un iPad con iOS 17: un lienzo de más de 16,777,216 píxeles no pinta, y no avisa.
    await page.addInitScript(() => {
      const original = CanvasRenderingContext2D.prototype.fillRect;
      CanvasRenderingContext2D.prototype.fillRect = function (x, y, w, h) {
        if (this.canvas.width * this.canvas.height > 16_777_216) return;
        original.call(this, x, y, w, h);
      };
    });
    await abrir(page, obra, pdf);

    const base = visor(page).locator('image').first();
    await expect(base).toHaveAttribute('width', '5200');
    await expect(base).toHaveAttribute('height', '3400');
    const pixeles = await base.evaluate(async (el) => {
      const img = new Image();
      img.src = el.getAttribute('href')!;
      await img.decode();
      return [img.naturalWidth, img.naturalHeight];
    });
    expect(pixeles[0]! * pixeles[1]!).toBeLessThanOrEqual(16_777_216);
    expect(pixeles[0]!).toBeGreaterThan(5000);

    // Entre la escala de la base (0.974) y 1 píxel por unidad ya hace falta el detalle.
    await acercar(page, MARCADOR, 0.975);
    await expect(detalle(page)).toHaveCount(1);
    await acercar(page, MARCADOR);
    await expect(detalle(page)).toHaveCount(1);
    await cadaCuadroEnSuLugar(page);
  });
});
