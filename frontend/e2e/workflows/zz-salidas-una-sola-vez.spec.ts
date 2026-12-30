import { execFileSync } from 'node:child_process';

import type { APIRequestContext, Locator, Page } from '@playwright/test';

import { entrarComo, expect, llamarApi, planoQuieto, test } from '../infraestructura';

/**
 * Cada salida de instalación cuenta una sola vez (D1), de punta a punta:
 *  1. Un punto se guarda sin partida, se vuelve salida de contacto y cuenta una vez, en instalaciones.
 *  2. Un punto guardado en una partida ajena deja de contar ahí al volverse salida, y la pantalla lo dice.
 *  3. Enlazar a una partida algo que ya es salida pregunta antes; lo que queda contando dos veces se ve en «Presupuesto» y se quita con «Dejar de contar ahí».
 *
 * Rango de alto de castillo reservado: 43.0 (no crea muros ni castillos).
 * Con `E2E_CAPTURAS=<carpeta>` guarda las pantallas en 1440, 720 y 390, en claro y oscuro.
 */

/** Liga la partida a su nodo del árbol, como nacen las de una obra generada (`POST /actividades` no la liga). */
function ligarPartida(actividadId: string, nodoId: string): void {
  execFileSync('psql', [process.env.DATABASE_URL!, '-v', 'ON_ERROR_STOP=1', '-qc', `update actividad set prototipo_nodo_id = '${nodoId}' where id = '${actividadId}'`]);
}

async function asegurarConcepto(request: APIRequestContext, clave: string): Promise<string> {
  const buscar = async () => (await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/conceptos')).find((c) => c.clave === clave)?.id;
  const existente = await buscar();
  if (existente) return existente;
  const unidades = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/unidades');
  try {
    return (
      await llamarApi<{ id: string }>(request, 'control', 'POST', '/conceptos', {
        tipo: 'concepto', clave, descripcion: `Concepto ${clave} del catálogo`, unidad_id: unidades.find((u) => u.clave === 'pza')!.id,
      })
    ).id;
  } catch {
    // Otra corrida lo creó a la vez.
    return (await buscar())!;
  }
}

async function prepararEscena(request: APIRequestContext) {
  const sufijo = (Date.now().toString(36) + Math.floor(Math.random() * 100)).toUpperCase();
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
    clave: `SAL-${sufijo}`.slice(0, 20),
  });
  await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/arbol/propio`);
  const [base] = await llamarApi<{ nivel_id: string; etapa_id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  const nodo = (cuerpo: Record<string, unknown>) => llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/arbol/nodos`, cuerpo);
  const partida = async (capitulo: string, rama: string, clave: string) => {
    const concepto = await asegurarConcepto(request, clave);
    const raiz = await nodo({ tipo: 'nivel', nombre: capitulo });
    const etapa = await nodo({ tipo: 'etapa', parent_id: raiz.id, nombre: rama });
    const hoja = await nodo({ tipo: 'concepto', parent_id: etapa.id, concepto_id: concepto });
    const actividad = await llamarApi<{ id: string }>(request, 'residente', 'POST', '/actividades', {
      obra_id: obra.id, descripcion: rama, orden_cambio: `OC-${sufijo}`, cant_base: '1', precio_unitario: '10', precio_destajo: '5',
      concepto_id: concepto, nivel_id: base!.nivel_id, etapa_id: base!.etapa_id,
    });
    ligarPartida(actividad.id, hoja.id);
    return actividad.id;
  };
  const ventana = await partida('CANCELERÍA', 'CANCELERÍA PB', 'CAN-01');
  const contactos = await partida('INSTALACIONES', 'INSTALACIONES PB', 'IEC-01011');
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: `PB ${sufijo}`, archivo_url: `planos/sal-${sufijo}.dwg` });
  await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre: 'Losa PB', altura_libre_m: '2.50', espesor_m: '0.14' });
  // La medición que alimenta la ventana: meter en ella un trazo es enlazarlo.
  const medicion = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${plano.id}/mediciones`, { nombre: 'Ventanas', tipo: 'conteo' });
  await llamarApi(request, 'control', 'POST', `/mediciones/${medicion.id}/asignaciones`, { actividad_id: ventana, medida: 'conteo' });
  return { obraId: obra.id, planoId: plano.id, ventana, contactos, medicion: medicion.id };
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

test.use({ deviceScaleFactor: 2 });

test.describe('Cuantificador · cada salida cuenta una sola vez', () => {
  test.setTimeout(240_000);

  test('guardar sin partida, volver salida, el aviso, la pregunta y «Dejar de contar ahí»', async ({ page, request }) => {
    const e = await prepararEscena(request);
    /** La cantidad de cada partida, o `null` si no tiene nada medido («sin medir», que no es cero). */
    const medido = async (actividadId: string) => {
      const filas = await llamarApi<{ nodo_id: string; cantidad_medida: string | number; enlaces_vigentes: number }[]>(request, 'control', 'GET', `/obras/${e.obraId}/cuantificacion`);
      const fila = filas.find((f) => f.nodo_id === actividadId);
      return !fila || (fila.enlaces_vigentes === 0 && Number(fila.cantidad_medida) === 0) ? null : Number(fila.cantidad_medida);
    };
    const trazos = async () =>
      (await llamarApi<{ features: unknown[] }>(request, 'control', 'GET', `/planos/${e.planoId}/trazos`)).features;
    const preguntas: string[] = [];
    page.on('dialog', (d) => {
      preguntas.push(d.message());
      void d.accept();
    });

    await page.setViewportSize({ width: 1440, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.planoId}`);
    const lienzo = page.getByRole('img', { name: 'Plano con sus trazos' });
    await planoQuieto(page, lienzo, { vacio: true });
    const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
    const clic = async (fx: number, fy: number) => {
      const caja = (await lienzo.boundingBox())!;
      await page.mouse.click(caja.x + caja.width * fx, caja.y + caja.height * fy);
    };
    const salidaDeContacto = async () => {
      const asignar = page.getByTestId('asignar-trazo');
      await asignar.locator('summary').click();
      await asignar.getByLabel('Aparato de la salida eléctrica del punto').selectOption('contacto');
      await asignar.getByRole('button', { name: 'Medir una salida eléctrica con este punto' }).click();
    };

    // 1. Se guarda sin partida y luego se vuelve salida: cuenta una vez, en instalaciones.
    await barra.getByRole('button', { name: 'Punto', exact: true }).click();
    await clic(0.35, 0.4);
    const alta = page.getByRole('dialog');
    await expect(alta.getByRole('button', { name: 'Guardar sin partida' })).toBeVisible();
    await capturar(page, '1-guardar-sin-partida', alta);
    await alta.getByRole('button', { name: 'Guardar sin partida' }).click();
    await expect(page.getByRole('status')).toContainText('Trazo guardado, todavía sin enlace');
    expect(await trazos()).toHaveLength(1);
    // El aviso sale antes de que el plano pinte el punto: sin esperarlo, el clic cae en vacío.
    await expect(page.locator('.visor__trazo')).toHaveCount(1);
    await barra.getByRole('button', { name: 'Seleccionar', exact: true }).click();
    await clic(0.35, 0.4);
    await salidaDeContacto();
    await expect(page.getByRole('status')).toContainText('agregada a «Losa PB» con este punto');
    await expect(page.getByRole('status')).not.toContainText('dejó de contar');
    await expect.poll(() => medido(e.contactos)).toBe(1);
    expect(await medido(e.ventana)).toBeNull();

    // 2. Un punto guardado en la ventana deja de contar ahí al volverse salida, y se dice.
    await barra.getByRole('button', { name: 'Punto', exact: true }).click();
    await clic(0.6, 0.4);
    await alta.getByLabel('Actividad 1').selectOption(e.ventana);
    await alta.getByLabel('Medida').selectOption('conteo');
    await alta.getByRole('button', { name: 'Guardar trazo' }).click();
    await expect.poll(() => medido(e.ventana)).toBe(1);
    await expect(page.locator('.visor__trazo')).toHaveCount(2);
    await barra.getByRole('button', { name: 'Seleccionar', exact: true }).click();
    await clic(0.6, 0.4);
    await salidaDeContacto();
    await expect(page.getByRole('status')).toContainText('El punto dejó de contar en CAN-01');
    await expect(page.getByRole('status')).toContainText('(CANCELERÍA PB)');
    await capturar(page, '2-dejo-de-contar', page.getByRole('status'));
    await expect.poll(() => medido(e.ventana)).toBeNull();
    await expect.poll(() => medido(e.contactos)).toBe(2);
    expect(preguntas).toHaveLength(0);

    // 3. El primero, que ya es salida, se mete en una medición de la ventana: pregunta antes y, al aceptar, cuenta también ahí.
    await clic(0.35, 0.4);
    await page.getByLabel('Medición', { exact: true }).selectOption(e.medicion);
    await expect.poll(() => medido(e.ventana)).toBe(1);
    expect(preguntas).toEqual(['Este punto ya cuenta como salida de contacto. Si lo enlazas, cuenta también aquí.']);

    await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.planoId}`);
    await page.getByRole('tablist', { name: 'Vistas de los artefactos' }).getByRole('tab', { name: /^En la obra/ }).click();
    const dobles = page.getByTestId('salidas-en-otra-partida');
    await expect(dobles).toContainText('1 salida también cuenta en otra partida');
    await expect(dobles).toContainText('Salida de contacto');
    await expect(dobles).toContainText('(CANCELERÍA PB)');
    await capturar(page, '3-cuenta-en-otra-partida', dobles);
    await dobles.getByRole('button', { name: 'Dejar de contar ahí' }).click();
    await expect(dobles).toHaveCount(0);
    await expect.poll(() => medido(e.ventana)).toBeNull();
    expect(await medido(e.contactos)).toBe(2);
  });
});
