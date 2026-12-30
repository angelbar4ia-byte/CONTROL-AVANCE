import type { APIRequestContext, Locator, Page } from '@playwright/test';

import { cajaEstable, entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * Las líneas principales de agua y drenaje (I2), de punta a punta:
 *  1. Se cargan y se validan; al validar se ve cuánto cubre cada concepto.
 *  2. La línea se traza siguiendo el recorrido, en dos tramos; lleva una sola etiqueta y cuenta una.
 *  3. Al pasarse de lo que cubre lo mayor se dice cuánto falta.
 *  4. Se elige otra a mano y se le pone subida; se borra un tramo y se deshace sin perder ninguna de las dos.
 *
 * Se llama `zzz-` porque carga artefactos de instalación en la organización, como `zzz-muebles-de-instalacion`.
 * Rango de alto de castillo reservado: 45.0 (no crea muros ni castillos).
 * Con `E2E_CAPTURAS=<carpeta>` guarda las pantallas en 1440, 720 y 390, en claro y oscuro.
 *
 * Corre al final (`zzzz-`): «Cargar muebles de instalación» carga la biblioteca entera para la organización, con los elementos cuyos conceptos existan en ese
 * momento. Antes de `zzz-muebles-de-instalacion` dejaría a medias los muebles que ese recorrido usa.
 */

const CLAVES = [
  'IHD-02002', 'IHD-02003', 'IHD-02001', 'IHD-02102', 'IHD-02103', 'IHD-02101', 'ISN-02003', 'ISN-02001', 'ISN-02005', 'ISN-02002', 'ISN-02004',
  'IHD-02203', 'IHD-02201', 'IHD-02202', 'IHD-02220',
];

interface Linea {
  readonly largo_m: number;
  readonly tramos: number;
  readonly clave: string;
  readonly cubre_m: number;
  readonly elegida: boolean;
}
interface Puesto {
  readonly id: string;
  readonly trazo_id: string;
  readonly subida_m: number;
  readonly lineas: readonly Linea[];
}

/** Una obra con su hoja, y la línea de agua fría presupuestada. */
async function prepararEscena(request: APIRequestContext) {
  const unidades = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/unidades');
  const conceptos = async () => llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/conceptos');
  const hay = new Set((await conceptos()).map((c) => c.clave));
  for (const clave of CLAVES.filter((c) => !hay.has(c))) {
    await llamarApi(request, 'control', 'POST', '/conceptos', {
      tipo: 'concepto', clave, descripcion: `Concepto ${clave} del catálogo`, unidad_id: unidades.find((u) => u.clave === 'pza')!.id,
    });
  }
  const sufijo = (Date.now().toString(36) + Math.floor(Math.random() * 100)).toUpperCase();
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
    clave: `LIN-${sufijo}`.slice(0, 20),
  });
  const [base] = await llamarApi<{ nivel_id: string; etapa_id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  const todos = await conceptos();
  for (const clave of ['IHD-02002', 'IHD-02003', 'IHD-02001']) {
    await llamarApi(request, 'residente', 'POST', '/actividades', {
      obra_id: obra.id, descripcion: `Línea ${clave}`, orden_cambio: `OC-${sufijo}`, cant_base: '1', precio_unitario: '10', precio_destajo: '5',
      concepto_id: todos.find((c) => c.clave === clave)!.id, nivel_id: base!.nivel_id, etapa_id: base!.etapa_id,
    });
  }
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: `PB ${sufijo}`, archivo_url: `planos/lin-${sufijo}.dwg` });
  await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre: 'Losa PB', altura_libre_m: '2.50', espesor_m: '0.14' });
  // Dos puntos en las esquinas: así la hoja en blanco queda encuadrada desde el principio y no se mueve al trazar.
  for (const wkt of ['POINT(0 0)', 'POINT(1000 700)']) {
    await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: wkt, enlaces: [] });
  }
  return { obraId: obra.id, planoId: plano.id };
}

/** Las pantallas en los tres anchos y los dos temas, solo si se piden; nunca se salen a lo ancho. */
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

/** Antes de medir sobre el plano: la barra de niveles llega después que los trazos, pasa a otro renglón y lo baja. */
async function planoQuieto(page: Page, lienzo: Locator): Promise<void> {
  await expect(lienzo).toHaveAttribute('data-encuadre', 'listo');
  await expect(page.getByTestId('barra-de-niveles').locator('button[aria-pressed]').first()).toBeVisible();
  await cajaEstable(page, lienzo);
}

test.use({ deviceScaleFactor: 2 });

test.describe('Cuantificador · líneas principales', () => {
  test.setTimeout(150_000);

  test('cargar, validar, trazar en dos tramos, pasarse del largo, elegir a mano, borrar un tramo y deshacer', async ({ page, request }) => {
    const e = await prepararEscena(request);
    const puestos = () => llamarApi<Puesto[]>(request, 'control', 'GET', `/planos/${e.planoId}/artefactos`);
    const laLinea = async () => (await puestos())[0]?.lineas[0];
    page.on('dialog', (d) => void d.accept());

    await page.setViewportSize({ width: 1440, height: 1000 });
    await entrarComo(page, 'control');
    const ir = () => page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.planoId}`);
    await ir();
    const lienzo = page.getByRole('img', { name: 'Plano con sus trazos' });
    await planoQuieto(page, lienzo);
    // La escala sale de lo que se ve: el ancho del lienzo vale 80 m.
    const [, , ancho] = (await lienzo.getAttribute('viewBox'))!.split(/\s+/).map(Number);
    await llamarApi(request, 'control', 'PUT', `/planos/${e.planoId}/escala`, { punto_a: [0, 0], punto_b: [ancho, 0], distancia_m: '80' });
    await ir();
    await planoQuieto(page, lienzo);
    const enElPlano = async (fx: number, fy: number) => {
      const caja = (await lienzo.boundingBox())!;
      return { x: caja.x + caja.width * fx, y: caja.y + caja.height * fy };
    };
    const clic = async (fx: number, fy: number) => {
      const p = await enElPlano(fx, fy);
      await page.mouse.click(p.x, p.y);
    };
    const apuntar = async (fx: number, fy: number) => {
      const p = await enElPlano(fx, fy);
      await page.mouse.move(p.x, p.y);
    };

    // 1. Cargar y validar.
    await page.getByRole('tab', { name: 'Instalaciones' }).click();
    const paleta = page.getByTestId('paleta-de-instalaciones');
    await paleta.getByRole('button', { name: 'Cargar muebles de instalación' }).click();
    const grupo = paleta.getByRole('region', { name: 'Líneas principales' });
    const aguaFria = grupo.getByRole('button', { name: /Línea principal de agua fría/ });
    await expect(aguaFria).toBeVisible({ timeout: 30_000 });
    const validar = paleta.getByRole('button', { name: /^Validar muebles/ });
    if (await validar.isVisible()) {
      await validar.click();
      const hoja = page.getByRole('dialog', { name: 'Validar muebles' });
      await expect(hoja.getByRole('listitem').first()).toBeVisible({ timeout: 30_000 });
      const suya = hoja.locator('li[data-mueble="Línea principal de agua fría"]');
      await expect(suya).toContainText('27 m IHD-02002 · 48 m IHD-02003 · 60 m IHD-02001');
      await suya.scrollIntoViewIfNeeded();
      await capturar(page, '1-validar-lineas', suya);
      const vistos = hoja.getByLabel(/Vi los avisos/);
      if (await vistos.isVisible()) await vistos.check();
      await hoja.getByRole('button', { name: /^Validar \d+/ }).click();
      await expect(hoja).toBeHidden({ timeout: 30_000 });
    }
    await expect(aguaFria).toBeEnabled();
    await expect(aguaFria.locator('.instalaciones__simbolo')).toHaveClass(/is-linea-af/);
    await capturar(page, '2-paleta', grupo);

    // 2. Dos tramos: el primero en L, que termina con doble clic; el ramal, con Enter.
    await aguaFria.click();
    const trazando = page.getByTestId('trazando-con');
    const largo = page.getByTestId('largo-de-la-linea');
    await expect(trazando).toContainText('doble clic o Enter');
    await clic(0.3, 0.4);
    await apuntar(0.45, 0.4);
    await expect(largo).toHaveText(/^\d+\.\d de 27 m$/);
    await clic(0.45, 0.4);
    const fin = await enElPlano(0.45, 0.55);
    await page.mouse.dblclick(fin.x, fin.y);
    await expect.poll(async () => (await puestos()).length, { timeout: 30_000 }).toBe(1);
    await clic(0.45, 0.4);
    await clic(0.55, 0.4);
    await page.keyboard.press('Enter');
    await expect.poll(async () => (await laLinea())?.tramos, { timeout: 30_000 }).toBe(2);
    const dos = (await laLinea())!;
    const marcas = page.getByTestId('marca-de-artefacto');
    await expect(marcas).toHaveCount(1);
    await expect(marcas).toContainText(`AF · ${dos.largo_m.toFixed(1)} m`);
    await expect(lienzo.locator('.is-linea-principal.is-linea-af')).toHaveCount(2);
    // La etiqueta cae en el tramo vertical de la L: va a un lado, no encima de la línea.
    await expect(marcas.locator('text')).toHaveAttribute('text-anchor', 'start');

    // 3. Lo que se está dibujando se pasa de los 60 m.
    await clic(0.2, 0.7);
    await clic(0.8, 0.7); // queda marcado: el largo no depende de dónde esté el cursor al cambiar de ancho
    await expect(largo).toContainText('de 60 m');
    await expect(largo).toContainText(/Faltan \d+\.\d m por cubrir/);
    await capturar(page, '3-faltan-al-trazar', trazando);
    await page.keyboard.press('Escape'); // descarta lo que se dibujaba
    await page.keyboard.press('Escape'); // y suelta la línea
    await expect(trazando).toBeHidden();

    // 4. El panel de un tramo: elegir otra a mano y ponerle subida.
    await page.getByRole('region', { name: 'Paletas de herramientas' }).getByRole('button', { name: 'Seleccionar', exact: true }).click();
    await clic(0.38, 0.4);
    const elegido = page.getByTestId('artefacto-colocado');
    const resumen = elegido.getByTestId('linea-del-tramo');
    await expect(resumen).toContainText(`${dos.largo_m.toFixed(1)} m en 2 tramos · cuenta 1 ${dos.clave}`);
    await expect(elegido.getByRole('button', { name: 'Quitar artefacto' })).toBeVisible();
    await expect(elegido.getByRole('button', { name: 'Girar símbolo' })).toHaveCount(0); // una línea no gira
    await elegido.getByLabel(/^Cuál se cuenta en/).selectOption({ label: '60 m · IHD-02001' });
    await expect(resumen).toContainText('cuenta 1 IHD-02001, que cubre 60 m', { timeout: 30_000 });
    const subida = elegido.getByLabel('Subida (m)');
    await subida.fill('2.7');
    await subida.press('Enter');
    await expect.poll(async () => (await laLinea())?.largo_m, { timeout: 30_000 }).toBeCloseTo(dos.largo_m + 2.7, 2);
    await expect(resumen).toContainText(`${(await laLinea())!.largo_m.toFixed(1)} m en 2 tramos`);
    await capturar(page, '4-panel-del-tramo', resumen);
    await capturar(page, '5-linea-en-el-plano', lienzo);
    const antes = (await laLinea())!;

    // Borrar el tramo elegido y deshacer: vuelve con su subida y la línea conserva lo elegido.
    await clic(0.38, 0.4); // saca el cursor del campo de la subida
    await expect(elegido.getByTestId('linea-del-tramo')).toBeVisible();
    await page.keyboard.press('Delete');
    await page.getByRole('dialog', { name: 'Borrar trazo' }).getByRole('button', { name: 'Borrar trazo' }).click();
    await expect.poll(async () => (await laLinea())?.tramos, { timeout: 30_000 }).toBe(1);
    await expect(marcas).toHaveCount(1);
    expect((await laLinea())!.elegida).toBe(true);
    await page.keyboard.press('Control+z');
    await expect.poll(async () => (await laLinea())?.tramos, { timeout: 30_000 }).toBe(2);
    const despues = (await laLinea())!;
    expect([despues.clave, despues.elegida]).toEqual(['IHD-02001', true]);
    expect(despues.largo_m).toBeCloseTo(antes.largo_m, 2);
    expect((await puestos()).map((p) => p.subida_m).sort()).toEqual([0, 2.7]);
  });
});
