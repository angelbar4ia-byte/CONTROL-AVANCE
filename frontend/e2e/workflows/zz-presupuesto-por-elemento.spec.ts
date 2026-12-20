import type { APIRequestContext, Page } from '@playwright/test';

import { cajaEstable, entrarComo, expect, llamarApi, test, type Rol } from '../infraestructura';

/**
 * Presupuesto como catálogo guía, fase P2: manera 3 «por elemento» y versiones de concepto por cambio de parámetro.
 *  1. En Elementos se elige el elemento a trazar; en Presupuesto se elige el concepto (se marcan los suyos, sin agregar texto a la tabla) y se traza:
 *     el trazo queda ligado al elemento, a la partida y al concepto; la cantidad la escribe el aporte del dominio y `cant_base` no se toca.
 *  2. Con un concepto que no toma del elemento no se traza (se explica por qué) y no queda un trazo suelto.
 *  3. Sin concepto elegido tampoco se traza; el rótulo de la paleta Construir lo dice.
 *  4. Cada cambio de parámetro del elemento crea una versión nueva del concepto: se ve en Elementos (historial) y en el rótulo al trazar.
 *  5. El rótulo (elemento + concepto) queda visible y sin taparse a 1280 y a 1024 px.
 */

interface Escena {
  readonly obraId: string;
  readonly planoId: string;
  readonly sufijo: string;
  /** El elemento (castillo) y la partida cuyo concepto toma de él; y otra partida de otro concepto, que no. */
  readonly elementoId: string;
  readonly elementoClave: string;
  readonly propia: { id: string; concepto_id: string; concepto_clave: string };
  readonly ajena: { id: string; concepto_id: string; concepto_clave: string };
}

interface Actividad {
  readonly id: string;
  readonly concepto_id: string | null;
  readonly concepto_clave: string | null;
  readonly cant_base: string;
}

/** Un valor distinto en cada llamada, cerca de `base` (seis decimales): para que dos corridas no creen el mismo elemento. */
function unico(base: number): number {
  return Number((base + (Date.now() % 100_000) / 1_000_000 + Math.random() / 10_000_000).toFixed(7));
}

async function prepararEscena(request: APIRequestContext, etiqueta: string): Promise<Escena> {
  const sufijo = `${Date.now().toString(36).toUpperCase()}${Math.floor(Math.random() * 1000)}`;
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    clave: `${etiqueta}-${sufijo}`,
  });
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, {
    nombre: `Elemento ${sufijo}`,
    archivo_url: `planos/elemento-${sufijo}.dwg`,
  });
  // La partida «propia» es de un concepto en piezas, que el castillo sí puede pagar (el catálogo semilla de los E2E es todo en m²); la «ajena», una del prototipo.
  const unidades = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/unidades');
  const concepto = await llamarApi<{ id: string; clave: string }>(request, 'control', 'POST', '/conceptos', {
    tipo: 'concepto',
    clave: `CP-${sufijo}`,
    descripcion: `Castillo por pieza ${sufijo}`,
    unidad_id: unidades.find((u) => u.clave === 'pza')!.id,
  });
  const puesta = await llamarApi<{ actividad_id: string }>(request, 'control', 'POST', `/obras/${obra.id}/cuantificador/conceptos/${concepto.id}/actividad`);
  const ajena = (await llamarApi<Actividad[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`)).find((a) => a.concepto_id && a.id !== puesta.actividad_id);
  expect(ajena, 'la obra de prueba trae partidas del prototipo').toBeDefined();
  const propia = { id: puesta.actividad_id, concepto_id: concepto.id, concepto_clave: concepto.clave };
  const elementoClave = `KE-${sufijo}`;
  // El catálogo no admite dos elementos idénticos: el desperdicio, único por escena, distingue a este castillo de los de otras corridas.
  const elemento = await llamarApi<{ id: string }>(request, 'control', 'POST', '/elementos-parametricos', {
    clave: elementoClave,
    nombre: `Castillo ${sufijo}`,
    tipo: 'castillo',
    parametros: { desp: unico(5) },
  });
  await llamarApi(request, 'control', 'PUT', `/elementos-parametricos/${elemento.id}/conceptos/${propia.concepto_id}`, {
    unidad: 'pza',
    toma: { concreto: true, acero: true },
  });
  return { obraId: obra.id, planoId: plano.id, sufijo, elementoId: elemento.id, elementoClave, propia, ajena: { id: ajena!.id, concepto_id: ajena!.concepto_id!, concepto_clave: ajena!.concepto_clave! } };
}

async function abrir(page: Page, rol: Rol, e: Escena, ancho = 1280): Promise<void> {
  await page.setViewportSize({ width: ancho, height: 900 });
  await entrarComo(page, rol);
  await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.planoId}`);
}

/** Elementos → «Trazar por elemento»: deja el elemento y pasa a Presupuesto. */
async function elegirElemento(page: Page, e: Escena): Promise<void> {
  await page.getByRole('tab', { name: /^Elementos/ }).click();
  await page.getByRole('button', { name: `Trazar por elemento ${e.elementoClave}` }).click();
  await expect(page.getByRole('tab', { name: /^Presupuesto/ })).toHaveAttribute('aria-selected', 'true');
}

async function expandirTodo(page: Page): Promise<void> {
  const expandir = page.getByRole('button', { name: 'Expandir todo el árbol' });
  if (await expandir.isVisible()) await expandir.click();
}

const filaDe = (page: Page, clave: string) => page.getByTestId('fila-del-concepto').filter({ hasText: clave }).first();

async function trazarPunto(page: Page): Promise<void> {
  // El panel de opciones tapa la izquierda del lienzo: el clic va a la derecha.
  const c = await cajaEstable(page, page.getByRole('img', { name: 'Plano con sus trazos' }));
  await page.mouse.click(c.x + c.width * 0.8, c.y + c.height * 0.7);
}

const guiaDelPlano = (request: APIRequestContext, planoId: string) =>
  llamarApi<{ trazos: { trazo_id: string; elemento_id: string; concepto_guia_id: string | null; actividad_guia_id: string | null }[] }>(
    request,
    'control',
    'GET',
    `/planos/${planoId}/elementos-parametricos`,
  );

test.describe('Cuantificador · presupuesto por elemento (manera 3)', () => {
  test.setTimeout(150_000);

  test('se elige el elemento, se elige el concepto en Presupuesto y el trazo queda ligado a los dos sin falsear cantidades', async ({ page, request }) => {
    const e = await prepararEscena(request, 'PEL');
    const antes = await llamarApi<Actividad[]>(request, 'control', 'GET', `/obras/${e.obraId}/actividades`);
    await abrir(page, 'control', e);
    await elegirElemento(page, e);

    // La tabla sigue con sus cuatro columnas: lo del elemento va aparte (una raya en las filas suyas y el aviso de arriba), no en la columna izquierda.
    await expandirTodo(page);
    const encabezado = page.locator('.arbol__encabezado');
    for (const columna of ['Clave', 'Descripción', 'Unidad', 'Cantidad']) await expect(encabezado).toContainText(columna);
    await expect(page.getByTestId('elemento-a-trazar')).toContainText(e.elementoClave);
    const propia = filaDe(page, e.propia.concepto_clave);
    await expect(propia).toHaveAttribute('data-del-elemento', 'si');
    await expect(filaDe(page, e.ajena.concepto_clave)).not.toHaveAttribute('data-del-elemento', 'si');
    await expect(propia.locator('.arbol__clave')).not.toContainText(e.elementoClave);
    await expect(propia.locator('.arbol__activar')).not.toContainText(e.elementoClave);

    // Rótulo de la paleta Construir: qué elemento se está trazando y que falta el concepto.
    const rotulo = page.getByTestId('rotulo-de-elemento');
    await expect(rotulo).toContainText(`Elemento ${e.elementoClave}`);
    await expect(rotulo).toHaveAttribute('data-estado', 'falta');

    // Se elige el concepto: el rótulo lo dice y ya se puede trazar.
    await propia.locator('.arbol__activar').click();
    await expect(rotulo).toContainText(`Concepto ${e.propia.concepto_clave}`);
    await expect(rotulo).toHaveAttribute('data-estado', 'listo');
    await trazarPunto(page);

    await expect.poll(async () => (await guiaDelPlano(request, e.planoId)).trazos.length).toBe(1);
    const trazo = (await guiaDelPlano(request, e.planoId)).trazos[0]!;
    expect(trazo.elemento_id).toBe(e.elementoId);
    expect(trazo.concepto_guia_id).toBe(e.propia.concepto_id);
    expect(trazo.actividad_guia_id).toBe(e.propia.id);

    // La cantidad la escribe el aporte del dominio (la partida mide su toma) y la base del presupuesto no se falsea.
    await expect
      .poll(async () => {
        const estado = await llamarApi<{ nodo_id: string; cantidad_medida: string | null }[]>(request, 'control', 'GET', `/obras/${e.obraId}/cuantificacion`);
        return Number(estado.find((n) => n.nodo_id === e.propia.id)?.cantidad_medida ?? 0);
      })
      .toBeGreaterThan(0);
    const despues = await llamarApi<Actividad[]>(request, 'control', 'GET', `/obras/${e.obraId}/actividades`);
    expect(despues.map((a) => [a.id, a.cant_base])).toEqual(antes.map((a) => [a.id, a.cant_base]));

    // El detalle del trazo dice con qué concepto se trazó.
    await page.keyboard.press('Escape');
    await page.getByRole('region', { name: 'Paletas de herramientas' }).getByRole('button', { name: 'Seleccionar', exact: true }).click();
    await trazarPunto(page);
    await expect(page.getByTestId('concepto-del-trazo-por-elemento')).toContainText(e.propia.concepto_clave);
  });

  test('doble clic abre la matriz a medir y el elemento sigue elegido', async ({ page, request }) => {
    const e = await prepararEscena(request, 'PEM');
    await abrir(page, 'control', e);
    await elegirElemento(page, e);
    await expandirTodo(page);
    const fila = filaDe(page, e.propia.concepto_clave);
    const matrices = fila.getByRole('button', { name: /^Matrices de / });
    await expect(matrices).toHaveAttribute('aria-expanded', 'false');
    await fila.locator('.arbol__activar').dblclick();
    await expect(matrices).toHaveAttribute('aria-expanded', 'true');
    // El concepto de la fila quedó elegido por el doble clic y el elemento sigue en el rótulo.
    await expect(page.getByTestId('rotulo-de-elemento')).toContainText(`Concepto ${e.propia.concepto_clave}`);
  });

  test('con un concepto que no toma del elemento no se traza y se explica por qué', async ({ page, request }) => {
    const e = await prepararEscena(request, 'PEA');
    await abrir(page, 'control', e);
    await elegirElemento(page, e);
    await expandirTodo(page);
    await filaDe(page, e.ajena.concepto_clave).locator('.arbol__activar').click();
    const rotulo = page.getByTestId('rotulo-de-elemento');
    await expect(rotulo).toHaveAttribute('data-estado', 'ajeno');
    await expect(rotulo).toContainText('no toma de este elemento');
    await trazarPunto(page);
    await expect(page.getByText(/no toma nada de/).first()).toBeVisible();
    // No quedó un trazo suelto.
    const trazos = await llamarApi<{ features: unknown[] }>(request, 'control', 'GET', `/planos/${e.planoId}/trazos`);
    expect(trazos.features).toHaveLength(0);
    expect((await guiaDelPlano(request, e.planoId)).trazos).toHaveLength(0);
  });

  test('sin concepto elegido no se traza', async ({ page, request }) => {
    const e = await prepararEscena(request, 'PES');
    await abrir(page, 'control', e);
    await elegirElemento(page, e);
    await trazarPunto(page);
    await expect(page.getByText(/elige en Presupuesto el concepto que mide/).first()).toBeVisible();
    const trazos = await llamarApi<{ features: unknown[] }>(request, 'control', 'GET', `/planos/${e.planoId}/trazos`);
    expect(trazos.features).toHaveLength(0);
  });

  test('cada cambio de parámetro crea una versión nueva del concepto, visible en Elementos y en el rótulo', async ({ page, request }) => {
    const e = await prepararEscena(request, 'PEV');
    await abrir(page, 'control', e);
    await page.getByRole('tab', { name: /^Elementos/ }).click();
    await page.getByRole('button', { name: `Ver ${e.elementoClave}` }).click();
    // Sin cambios de parámetro todavía no hay versiones del concepto.
    await expect(page.locator(`[data-versiones-del-concepto="${e.propia.concepto_clave}"]`)).toHaveCount(0);

    // Un cambio de parámetro (el desperdicio) crea la versión 2; la 1 es la receta de antes.
    const desperdicio = page.getByLabel(`Desperdicio de ${e.elementoClave}`);
    await desperdicio.fill(String(unico(6)));
    await desperdicio.press('Enter');
    const insignia = page.getByRole('button', { name: `Versiones de ${e.propia.concepto_clave}: la vigente es la 2` });
    await expect(insignia).toBeVisible();
    await insignia.click();
    const historial = page.getByRole('list', { name: `Historial de versiones de ${e.propia.concepto_clave}` });
    await expect(historial.locator('[data-version="2"]')).toContainText('desp');
    await expect(historial.locator('[data-version="1"]')).toContainText('antes del primer cambio');
    // Otro cambio, otra versión; el mismo valor no crea una.
    await desperdicio.fill(String(unico(7)));
    await desperdicio.press('Enter');
    await expect(page.getByRole('button', { name: `Versiones de ${e.propia.concepto_clave}: la vigente es la 3` })).toBeVisible();
    const versiones = await llamarApi<{ version: number }[]>(request, 'control', 'GET', `/conceptos/${e.propia.concepto_id}/versiones-por-parametro`);
    expect(versiones.map((v) => v.version)).toEqual([1, 2, 3]);

    // Al trazar por elemento, el rótulo dice la versión vigente del concepto.
    await page.getByRole('button', { name: `Trazar por elemento ${e.elementoClave}` }).click();
    await expandirTodo(page);
    await filaDe(page, e.propia.concepto_clave).locator('.arbol__activar').click();
    await expect(page.getByTestId('rotulo-de-elemento')).toContainText(`Concepto ${e.propia.concepto_clave} · v3`);
  });

  for (const ancho of [1280, 1024]) {
    test(`el rótulo del elemento y del concepto queda visible a ${ancho} px`, async ({ page, request }) => {
      const e = await prepararEscena(request, 'PER');
      await abrir(page, 'control', e, ancho);
      await elegirElemento(page, e);
      await expandirTodo(page);
      await filaDe(page, e.propia.concepto_clave).locator('.arbol__activar').click();
      const rotulo = page.getByTestId('rotulo-de-elemento');
      await expect(rotulo).toContainText(`Concepto ${e.propia.concepto_clave}`);
      await page.screenshot({ path: `test-results/presupuesto-por-elemento-${ancho}.png` });
      const r = (await rotulo.boundingBox())!;
      const opciones = await page.locator('.estacion__paneles').boundingBox();
      expect(r.x + r.width).toBeLessThanOrEqual(ancho);
      if (opciones) {
        const cruzan = r.x < opciones.x + opciones.width && r.x + r.width > opciones.x && r.y < opciones.y + opciones.height && r.y + r.height > opciones.y;
        expect(cruzan, 'el panel de opciones cubre el rótulo del elemento').toBe(false);
      }
    });
  }
});
