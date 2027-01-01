import type { APIRequestContext, Locator, Page } from '@playwright/test';

import { entrarComo, expect, llamarApi, planoQuieto, pulsarMarca, test } from '../infraestructura';

import { desagueDelMiniSplit } from './desague-del-mini-split';
import { recorridoDeLineasPrincipales } from './recorrido-de-lineas-principales';

/**
 * Los muebles de instalación completos (I1), de punta a punta:
 *  1. Se cargan y se validan los muebles.
 *  2. Un clic pone el baño entero y un solo Ctrl+Z lo quita.
 *  3. Tres contactos seguidos, quitar el último, girar uno y mover, borrar y deshacer dos veces con sus recorridos.
 *  4. Un punto ya dibujado recibe su mueble.
 *  5. «Buscar los iguales» propone un mueble sin contarlo, dice lo que ya está puesto y lo aceptado se puede deshacer.
 *  6. Las líneas principales (I2), que se cargan con la misma biblioteca: van en `recorrido-de-lineas-principales.ts`.
 *  7. El mini split con su desagüe en PVC HD de 1/2″: va en `desague-del-mini-split.ts`.
 *
 * Se llama `zzz-` porque corre al final: cargados los muebles en la organización, un punto ofrece «Poner un mueble» en lugar de las salidas.
 * Rango de alto de castillo reservado: 44.0 (no crea muros ni castillos).
 * Con `E2E_CAPTURAS=<carpeta>` guarda las pantallas en 1440, 720 y 390, en claro y oscuro.
 */

const CLAVES = [
  'IHD-01040', 'IHD-02040', 'MSA-01010', 'ISN-01040', 'ISN-01041', 'ISN-01042', 'ISN-01043', 'IEC-01010', 'IEC-01011', 'IEC-01012', 'IEC-02010',
  'IEC-10040', 'IEC-10041', 'IEC-10130', 'IEC-10150', 'IEC-11040', 'IEC-11041', 'IEC-11130', 'IEC-11150', 'IEC-01210', 'IEC-20010', 'IHD-01030',
  'IHD-02030', 'MSA-01030', 'ISN-01030', 'ISN-02030', 'IHD-01050', 'IHD-02050', 'MSA-01021', 'ISN-01053', 'ISN-02050', 'EQU-01040', 'IEC-01050',
  'IEC-02050', 'IEC-10010', 'IEC-11010',
];

async function asegurarCatalogo(request: APIRequestContext): Promise<void> {
  const unidades = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/unidades');
  const hay = new Set((await llamarApi<{ clave: string }[]>(request, 'control', 'GET', '/conceptos')).map((c) => c.clave));
  for (const clave of CLAVES.filter((c) => !hay.has(c))) {
    await llamarApi(request, 'control', 'POST', '/conceptos', {
      tipo: 'concepto', clave, descripcion: `Concepto ${clave} del catálogo`, unidad_id: unidades.find((u) => u.clave === 'pza')!.id,
    });
  }
}

async function prepararEscena(request: APIRequestContext, extension = 'dwg') {
  await asegurarCatalogo(request);
  const sufijo = (Date.now().toString(36) + Math.floor(Math.random() * 100)).toUpperCase();
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
    clave: `MUE-${sufijo}`.slice(0, 20),
  });
  await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/arbol/propio`);
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: `PB ${sufijo}`, archivo_url: `planos/mue-${sufijo}.${extension}` });
  await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre: 'Losa PB', altura_libre_m: '2.50', espesor_m: '0.14' });
  // A 1:50 sobre la rejilla: las piezas de un juego se ven separadas.
  await llamarApi(request, 'control', 'PUT', `/planos/${plano.id}/escala`, { punto_a: [0, 0], punto_b: [100, 0], distancia_m: '2' });
  return { obraId: obra.id, planoId: plano.id };
}

/** Las pantallas en los tres anchos y los dos temas, solo si se piden; nunca se salen a lo ancho. */
async function capturar(page: Page, que: string, mirar: Locator): Promise<void> {
  const carpeta = process.env.E2E_CAPTURAS;
  if (!carpeta) return;
  const antes = page.viewportSize()!;
  for (const ancho of [1440, 1280, 720, 390]) {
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

test.use({ deviceScaleFactor: 2 });

test.describe('Cuantificador · muebles de instalación', () => {
  test.setTimeout(150_000);
  // La segunda prueba usa los muebles que la primera carga y valida.
  test.describe.configure({ mode: 'serial' });

  test('cargar, validar, el baño de un clic, contactos, girar, mover y deshacer', async ({ page, request }) => {
    const e = await prepararEscena(request);
    type Trazo = { id: string; geometry: { type: string; coordinates: number[] | number[][] } };
    const trazos = async () =>
      (await llamarApi<{ features: Trazo[] }>(request, 'control', 'GET', `/planos/${e.planoId}/trazos`)).features;
    const puestos = async () =>
      llamarApi<{ id: string; nombre: string; trazo_id: string; giro_grados: number }[]>(request, 'control', 'GET', `/planos/${e.planoId}/artefactos`);
    /** Dónde está cada punto y cada línea, redondeado: para comparar antes y después. */
    const dibujo = async () =>
      (await trazos()).map((t) => JSON.stringify(t.geometry.coordinates, (_, v: unknown) => (typeof v === 'number' ? Math.round(v * 100) / 100 : v))).sort();
    page.on('dialog', (d) => void d.accept());

    await page.setViewportSize({ width: 1440, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.planoId}`);
    const lienzo = page.getByRole('img', { name: 'Plano con sus trazos' });
    await expect(lienzo).toBeVisible();
    const clic = async (fx: number, fy: number) => {
      const caja = (await lienzo.boundingBox())!;
      await page.mouse.click(caja.x + caja.width * fx, caja.y + caja.height * fy);
    };
    const marcas = page.getByTestId('marca-de-artefacto');

    // 1. Cargar y validar.
    await page.getByRole('tab', { name: 'Instalaciones' }).click();
    const paleta = page.getByTestId('paleta-de-instalaciones');
    await paleta.getByRole('button', { name: 'Cargar muebles de instalación' }).click();
    await expect(paleta.getByRole('button', { name: /^WC WC/ })).toBeVisible();
    await capturar(page, '1-paleta-sin-validar', paleta);
    const validar = paleta.getByRole('button', { name: /^Validar muebles/ });
    if (await validar.isVisible()) {
      await validar.click();
      const hoja = page.getByRole('dialog', { name: 'Validar muebles' });
      // La revisión llega del servidor: hasta entonces no hay muebles ni avisos.
      await expect(hoja.getByRole('listitem').first()).toBeVisible({ timeout: 30_000 });
      await capturar(page, '2-validar-varios', hoja);
      const vistos = hoja.getByLabel(/Vi los avisos/);
      if (await vistos.isVisible()) await vistos.check();
      await hoja.getByRole('button', { name: /^Validar \d+/ }).click();
      await expect(hoja).toBeHidden({ timeout: 30_000 });
    }

    // 2. El baño entero de un clic, y de un Ctrl+Z.
    await paleta.getByRole('button', { name: /^\d+ Baño completo$/ }).click();
    await clic(0.3, 0.35);
    await expect(marcas).toHaveCount(7, { timeout: 30_000 });
    // Sin orígenes marcados, los que faltan se dicen una sola vez.
    await expect(page.getByText('Faltan orígenes en esta hoja: toma o hidroneumático, bajada de aguas negras y centro de carga.')).toBeVisible();
    await expect(page.getByText('Falta marcar')).toHaveCount(0);
    await capturar(page, '3-bano-completo', lienzo);
    await page.keyboard.press('Escape');
    await page.keyboard.press('Control+z');
    await expect(marcas).toHaveCount(0, { timeout: 30_000 });
    expect(await trazos()).toHaveLength(0);

    // 3. Tres contactos seguidos sin esperar; Ctrl+Z quita el último.
    await paleta.getByRole('button', { name: /^\S+ Contacto$/ }).click();
    await clic(0.3, 0.3);
    await clic(0.45, 0.3);
    await clic(0.6, 0.3);
    await page.keyboard.press('Escape');
    await expect.poll(async () => (await puestos()).length, { timeout: 30_000 }).toBe(3);
    await page.keyboard.press('Control+z');
    await expect.poll(async () => (await puestos()).length).toBe(2);
    await expect(marcas).toHaveCount(2);

    // Girar el símbolo de uno.
    await marcas.first().locator('circle').click();
    const elegido = page.getByTestId('artefacto-colocado');
    await elegido.getByRole('button', { name: 'Girar símbolo' }).click();
    await expect.poll(async () => (await puestos()).some((c) => c.giro_grados === 90)).toBe(true);
    await capturar(page, '4-elegido-y-girado', elegido);

    // Quitar un elemento de ese mueble: se queda guardado.
    const ranura = elegido.getByRole('checkbox', { name: /^Ranura/ }).first();
    await ranura.uncheck();
    await expect
      .poll(async () => JSON.stringify(await llamarApi(request, 'control', 'GET', `/planos/${e.planoId}/artefactos`)).includes('"va":false'))
      .toBe(true);

    // 4. Con el centro de carga marcado, los contactos traen sus recorridos; mover uno con sus líneas, borrar y deshacer dos veces.
    const puntos = (await trazos()).filter((t) => t.geometry.type === 'Point').map((t) => t.geometry.coordinates as number[]);
    const [x0, y0] = puntos[0]!;
    const paso = Math.abs(puntos[1]![0]! - x0!);
    const origen = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${e.planoId}/trazos`, {
      version_plano: 1, capa: 'instalaciones', fuente: 'pdf', geometria_wkt: `POINT(${x0! + paso / 2} ${y0! + paso * 2})`,
    });
    await llamarApi(request, 'control', 'POST', `/planos/${e.planoId}/origenes-de-instalacion`, { servicio: 'electrica', trazo_id: origen.trazo_id, nombre: '' });
    await page.reload();
    await expect(marcas).toHaveCount(2);
    await planoQuieto(page, lienzo);
    await expect.poll(async () => (await trazos()).filter((t) => t.geometry.type === 'LineString').length).toBe(4);
    const antes = await dibujo();

    // Encerrar el primer contacto con sus dos líneas: una ventana arrastrada hacia arriba toma todo lo que toca.
    const circulo = (await marcas.first().locator('circle').boundingBox())!;
    const centro = { x: circulo.x + circulo.width / 2, y: circulo.y + circulo.height / 2 };
    await page.mouse.move(centro.x + 40, centro.y + 40);
    await page.mouse.down();
    await page.mouse.move(centro.x - 40, centro.y - 40, { steps: 6 });
    await page.mouse.up();
    await expect(page.getByTestId('trazos-elegidos')).toContainText('5 trazos elegidos');
    await capturar(page, '5-mueble-y-sus-lineas', page.getByTestId('trazos-elegidos'));

    // Arrastrar la marca de uno de los elegidos los mueve juntos.
    const marca = circulo;
    await page.mouse.move(marca.x + marca.width / 2, marca.y + marca.height / 2);
    await page.mouse.down();
    await page.mouse.move(marca.x + marca.width / 2 - 60, marca.y + marca.height / 2 - 40, { steps: 5 });
    await page.mouse.up();
    await expect.poll(dibujo).not.toEqual(antes);
    await page.keyboard.press('Delete');
    await expect.poll(async () => (await puestos()).length, { timeout: 30_000 }).toBe(1);
    await page.keyboard.press('Control+z');
    await expect.poll(async () => (await puestos()).length, { timeout: 30_000 }).toBe(2);
    await expect.poll(async () => (await trazos()).filter((t) => t.geometry.type === 'LineString').length).toBe(4);
    await expect(page.getByText(/^Deshecho: /)).toBeVisible(); // mientras deshace, la pantalla ignora la tecla
    await page.keyboard.press('Control+z');
    await expect.poll(dibujo, { timeout: 30_000 }).toEqual(antes);

    // 5. Un punto ya dibujado recibe su mueble.
    await page.getByRole('region', { name: 'Paletas de herramientas' }).getByRole('button', { name: 'Punto', exact: true }).click();
    const previos = new Set((await trazos()).map((t) => t.id));
    const nuevos = async () => (await trazos()).filter((t) => !previos.has(t.id));
    await clic(0.75, 0.6);
    await page.getByRole('dialog').getByRole('button', { name: 'Guardar sin partida' }).click();
    await expect.poll(async () => (await nuevos()).length).toBe(1);
    const punto = lienzo.locator(`[data-trazo-id="${(await nuevos())[0]!.id}"]`);
    await page.getByRole('region', { name: 'Paletas de herramientas' }).getByRole('button', { name: 'Seleccionar', exact: true }).click();
    await pulsarMarca(page, punto);
    const poner = page.getByTestId('poner-un-mueble');
    await capturar(page, '6-poner-un-mueble', poner);
    await poner.getByLabel('Mueble para este punto', { exact: true }).selectOption({ label: 'WC' });
    await poner.getByRole('button', { name: 'Poner el mueble' }).click();
    await expect.poll(async () => (await puestos()).length).toBe(3);
  });

  test('buscar los iguales de un mueble: se proponen sin contar, se quitan de uno en uno y se aceptan', async ({ page, request }) => {
    const e = await prepararEscena(request, 'png');
    const artefactos = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/artefactos');
    const puestos = async () => llamarApi<{ nombre: string }[]>(request, 'control', 'GET', `/planos/${e.planoId}/artefactos`);
    const contactos = async () => (await puestos()).filter((c) => c.nombre === 'Contacto').length;

    await entrarComo(page, 'control');
    // Una hoja blanca con cuatro «T», dibujada en el navegador.
    const base64 = await page.evaluate(() => {
      const hoja = document.createElement('canvas');
      hoja.width = 600;
      hoja.height = 400;
      const c = hoja.getContext('2d')!;
      c.fillStyle = '#fff';
      c.fillRect(0, 0, 600, 400);
      c.fillStyle = '#000';
      for (const [x, y] of [[100, 100], [300, 120], [180, 260], [440, 300]]) {
        c.fillRect(x!, y!, 20, 6);
        c.fillRect(x! + 7, y!, 6, 20);
      }
      return hoja.toDataURL('image/png').split(',')[1]!;
    });
    await page.route('**/api/v1/planos/*/archivo', (ruta) =>
      ruta.fulfill({ json: { url: `${new URL(page.url()).origin}/__e2e/muebles.png`, expira_en_segundos: 900, expira_en: new Date(Date.now() + 900_000).toISOString() } }),
    );
    await page.route('**/__e2e/muebles.png', (ruta) => ruta.fulfill({ contentType: 'image/png', body: Buffer.from(base64, 'base64') }));
    // Ya puestos: un contacto en la primera «T» y un apagador en la segunda.
    for (const [nombre, punto] of [['Contacto', 'POINT(110 110)'], ['Apagador', 'POINT(310 130)']]) {
      await llamarApi(request, 'control', 'POST', `/planos/${e.planoId}/artefactos`, {
        artefacto_id: artefactos.find((a) => a.nombre === nombre)!.id, version_plano: 1, instancias: [{ geometria_wkt: punto }],
      });
    }

    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.planoId}`);
    const imagen = page.getByRole('img', { name: 'Plano con sus trazos' }).locator('image');
    await expect(imagen).toHaveCount(1);
    await expect(page.getByTestId('marca-de-artefacto')).toHaveCount(2);
    await planoQuieto(page, page.getByRole('img', { name: 'Plano con sus trazos' }));
    const caja = (await imagen.boundingBox())!;
    const clic = (ix: number, iy: number) => page.mouse.click(caja.x + (ix * caja.width) / 600, caja.y + (iy * caja.height) / 400);
    await page.getByRole('region', { name: 'Paletas de herramientas' }).getByRole('button', { name: 'Conteo automático', exact: true }).click();
    await clic(92, 92);
    await clic(128, 128);
    const hoja = page.getByRole('dialog', { name: 'Conteo automático' });
    await expect(hoja.getByTestId('coincidencias')).toContainText('4 coincidencias', { timeout: 30_000 });
    await hoja.getByLabel('Mueble que es').selectOption({ label: 'Contacto' });
    await capturar(page, '7-buscar-los-iguales', hoja);
    await hoja.getByRole('button', { name: 'Proponer 4' }).click();

    const propuestos = page.getByTestId('marca-propuesta');
    await expect(propuestos).toHaveCount(2);
    await expect(page.getByText('1 ya tenía su mueble puesto y no se propone. 1 no se propone: ahí ya hay Apagador.')).toBeVisible();
    expect(await contactos()).toBe(1);
    await capturar(page, '8-propuestos', page.getByTestId('muebles-propuestos'));
    await propuestos.first().locator('circle').click();
    await expect(propuestos).toHaveCount(1);
    await page.getByTestId('muebles-propuestos').getByRole('button', { name: 'Aceptar' }).click();
    await expect.poll(contactos).toBe(2);
    await expect(propuestos).toHaveCount(0);
    await page.keyboard.press('Control+z');
    await expect.poll(contactos).toBe(1);
  });

  test('borrar más de 200 elegidos y que falle la segunda llamada: lo borrado se dice y se deshace', async ({ page, request }) => {
    const e = await prepararEscena(request);
    const punto = (wkt: string) =>
      llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${e.planoId}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: wkt, enlaces: [] });
    // Dos líneas lejanas abren el encuadre; los 201 puntos quedan juntos al centro, lejos de las paletas.
    await punto('LINESTRING(-300 0, -300 140)');
    await punto('LINESTRING(440 0, 440 140)');
    for (let i = 0; i < 201; i += 1) await punto(`POINT(${(i % 15) * 10} ${Math.floor(i / 15) * 10})`);
    const cuantos = async () => (await llamarApi<{ features: unknown[] }>(request, 'control', 'GET', `/planos/${e.planoId}/trazos`)).features.length;

    await entrarComo(page, 'control');
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.planoId}`);
    const lienzo = page.getByRole('img', { name: 'Plano con sus trazos' });
    await expect(lienzo.locator('[data-trazo-id]')).toHaveCount(203);
    await planoQuieto(page, lienzo);
    const caja = await lienzo.evaluate((svg) => {
      const cajas = [...svg.querySelectorAll('[data-trazo-id]')].map((n) => n.getBoundingClientRect()).filter((c) => c.width > 0 && c.height < 100);
      return { x0: Math.min(...cajas.map((c) => c.left)), y0: Math.min(...cajas.map((c) => c.top)), x1: Math.max(...cajas.map((c) => c.right)), y1: Math.max(...cajas.map((c) => c.bottom)) };
    });
    await page.mouse.move(caja.x1 + 12, caja.y1 + 12);
    await page.mouse.down();
    await page.mouse.move(caja.x0 - 12, caja.y0 - 12, { steps: 6 });
    await page.mouse.up();
    await expect(page.getByTestId('trazos-elegidos')).toContainText('201 trazos elegidos');

    let llamadas = 0;
    await page.route('**/api/v1/trazos/eliminar', (ruta) => {
      llamadas += 1;
      return llamadas === 2 ? ruta.fulfill({ status: 500, json: { detail: 'sin conexión' } }) : ruta.continue();
    });
    page.on('dialog', (d) => void d.accept());
    await page.keyboard.press('Delete');
    await expect(page.getByText('Se borraron 200 trazos y no se borraron 1')).toBeVisible({ timeout: 30_000 });
    expect(await cuantos()).toBe(3);
    await page.keyboard.press('Control+z');
    await expect.poll(cuantos, { timeout: 90_000 }).toBe(203);
  });

  recorridoDeLineasPrincipales();
  desagueDelMiniSplit();
});
