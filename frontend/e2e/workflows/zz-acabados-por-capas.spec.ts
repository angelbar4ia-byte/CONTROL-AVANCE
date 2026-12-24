import type { APIRequestContext, Locator, Page } from '@playwright/test';

import { autorizarArtefacto, cajaEstable, entrarComo, expect, llamarApi, pulsarMarca, test } from '../infraestructura';

/**
 * Los acabados del muro por capas (A1e), de punta a punta:
 *  1. Poner las capas de la casa → artefacto con capas en sus dos caras → autorizarlo.
 *  2. Trazar dos muros en esquina → ver los m² de cada cara, con su lado marcado en el plano.
 *  3. Cambiar una capa y una cara en un muro → «Volver al artefacto».
 *  4. Elegir la partida de un concepto que cabe en dos → verlo en «Presupuesto».
 *
 * Rango de alto de castillo reservado: 40.0 (sus muros son de tabique: no crea castillos).
 * Con `E2E_CAPTURAS=<carpeta>` guarda las pantallas en 1440, 720 y 390, en claro y oscuro.
 */

const CONCEPTOS = [
  'ALB-01010', 'ALB-01012', 'ALB-01210', 'ALB-01212', 'ACA-01010', 'ACA-01020', 'ACA-20011', 'ACA-20020', 'ACA-03025', 'ACA-03047',
  'ACA-30010', 'ACA-30011', 'ACA-30012', 'ACA-30031', 'ACA-30032', 'ACA-20012', 'ACA-05010', 'ACA-02050', 'ACA-10010',
] as const;
const CON_M2 = /\d+\.\d{2} m²/;

async function asegurarConcepto(request: APIRequestContext, clave: string, unidad: string): Promise<string> {
  const buscar = async () => (await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/conceptos')).find((c) => c.clave === clave)?.id;
  const existente = await buscar();
  if (existente) return existente;
  const unidades = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/unidades');
  try {
    return (
      await llamarApi<{ id: string }>(request, 'control', 'POST', '/conceptos', {
        tipo: 'concepto', clave, descripcion: `Concepto ${clave} del catálogo`, unidad_id: unidades.find((u) => u.clave === unidad)!.id,
      })
    ).id;
  } catch {
    // Otra corrida lo creó a la vez.
    return (await buscar())!;
  }
}

async function prepararEscena(request: APIRequestContext) {
  const sufijo = Date.now().toString(36).toUpperCase() + Math.floor(Math.random() * 100);
  const ids = new Map<string, string>();
  for (const clave of CONCEPTOS) ids.set(clave, await asegurarConcepto(request, clave, 'm2'));
  ids.set('EST-02010', await asegurarConcepto(request, 'EST-02010', 'm2'));

  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
    clave: `CAP-${sufijo}`.slice(0, 20),
  });
  await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/arbol/propio`);
  const arbol = await llamarApi<{ nodos: { id: string; tipo: string }[] }>(request, 'control', 'GET', `/obras/${obra.id}/arbol`);
  const nivelPB = arbol.nodos.find((n) => n.tipo === 'nivel')!;
  const [base] = await llamarApi<{ nivel_id: string; etapa_id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  const rama = async (nombre: string, claves: readonly string[]) => {
    const etapa = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/arbol/nodos`, { tipo: 'etapa', parent_id: nivelPB.id, nombre });
    for (const clave of claves) {
      await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/arbol/nodos`, { tipo: 'concepto', parent_id: etapa.id, concepto_id: ids.get(clave) });
      await llamarApi(request, 'residente', 'POST', '/actividades', {
        obra_id: obra.id, descripcion: `${nombre} ${clave}`, orden_cambio: `OC-${sufijo}`, cant_base: '1', precio_unitario: '10', precio_destajo: '5',
        concepto_id: ids.get(clave), nivel_id: base!.nivel_id, etapa_id: base!.etapa_id,
      });
    }
  };
  // El repello cabe en dos ramas de la planta: es la duda que se resuelve a mano.
  await rama('ALBAÑILERÍAS PB', ['EST-02010', 'ALB-01010', 'ACA-01010']);
  await rama('CHIMENEA PB', ['ALB-01010']);
  await rama('PINTURA PB', ['ACA-03025']);

  const nombre = `Muro con capas ${sufijo}`;
  const plantilla = await llamarApi<{ id: string }>(request, 'control', 'POST', '/muro-plantillas', {
    nombre, clave: `CAP-${sufijo}`.slice(0, 40), tipo: 'tabique', material: 'tabique_rojo', ubicacion: 'interior',
  });
  const nivelDeObra = await llamarApi<{ id: string }>(request, 'control', 'PUT', `/obras/${obra.id}/niveles/${base!.nivel_id}`, { tipo: 'planta', cota_piso_m: '0' });
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: `Capas ${sufijo}`, archivo_url: `planos/capas-${sufijo}.dwg` });
  await llamarApi(request, 'control', 'PUT', `/planos/${plano.id}/nivel`, { nivel_de_obra_id: nivelDeObra.id });
  return { obraId: obra.id, planoId: plano.id, plantillaId: plantilla.id, nombre };
}

/** Las pantallas en los tres anchos y los dos temas, solo si se piden. */
async function capturar(page: Page, que: string, mirar?: Locator): Promise<void> {
  const carpeta = process.env.E2E_CAPTURAS;
  if (!carpeta) return;
  const antes = page.viewportSize()!;
  for (const ancho of [1440, 720, 390]) {
    await page.setViewportSize({ width: ancho, height: 1000 });
    for (const tema of ['claro', 'oscuro']) {
      await page.evaluate((t) => (document.documentElement.dataset.theme = t), tema);
      if (mirar) await mirar.scrollIntoViewIfNeeded();
      await page.screenshot({ path: `${carpeta}/${que}-${ancho}-${tema}.png`, animations: 'disabled' });
    }
  }
  await page.evaluate(() => (document.documentElement.dataset.theme = 'claro'));
  await page.setViewportSize(antes);
}

test.describe('Cuantificador · acabados del muro por capas', () => {
  test.setTimeout(240_000);

  test('capas de la casa, artefacto, dos muros en esquina, ajuste a mano y partida elegida', async ({ page, request }) => {
    const e = await prepararEscena(request);
    await page.setViewportSize({ width: 1440, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.planoId}`);
    const pestanas = page.getByRole('tablist', { name: 'Panel lateral' });

    // 1. El artefacto: poner las capas de la casa y ponérselas, con el teclado el «+ Capa».
    await pestanas.getByRole('tab', { name: /^Artefacto/ }).click();
    await page.getByRole('navigation', { name: 'Plantillas de muro' }).getByRole('button', { name: new RegExp(e.nombre) }).click();
    const acabados = page.getByRole('group', { name: 'Acabados del artefacto' });
    await expect(acabados.getByRole('region', { name: 'Fachada' })).toContainText('Sin acabados');
    await acabados.getByRole('button', { name: 'Capas de la organización' }).click();
    const catalogo = page.getByRole('dialog', { name: 'Capas de la organización' });
    await expect(catalogo.getByText('Cargando las capas…')).toHaveCount(0);
    const poner = catalogo.getByRole('button', { name: 'Poner las capas de la casa' });
    // La base es de todos los specs: si otra corrida ya las puso, ahí están.
    if (await poner.isVisible()) {
      await poner.click();
      await expect(catalogo.getByRole('status')).toContainText('Se pusieron: Repello');
    }
    await expect(catalogo.locator('[data-capa="Pintura Titan"]')).toContainText('ACA-03025');
    await capturar(page, '1-catalogo');
    await page.keyboard.press('Escape');

    const interior = acabados.getByRole('region', { name: 'Interior' });
    const agregar = interior.getByRole('button', { name: 'Agregar capa a interior' });
    for (const capa of ['Repello', 'Fina', 'Pintura Titan']) {
      await agregar.focus();
      await page.keyboard.press('Enter');
      await expect(interior.locator(`[data-capa="${capa}"]`)).toBeVisible();
    }
    await expect(interior.getByRole('img', { name: 'Capas de interior: Repello, Fina, Pintura Titan' })).toBeVisible();
    // La fachada lleva su repello: es lo que toma la cara que se declare «de fachada».
    const fachada = acabados.getByRole('region', { name: 'Fachada' });
    await fachada.getByRole('button', { name: 'Agregar capa a fachada' }).click();
    await expect(fachada.locator('[data-capa="Repello"]')).toBeVisible();
    // A 3.00 m sale una banda; a 4.20, las dos.
    await expect(interior.locator('[data-capa="Repello"]')).toContainText('ALB-01010 3.00 m²');
    await page.getByLabel('Alto del muro de muestra (m)').fill('4.2');
    await expect(interior.locator('[data-capa="Repello"]')).toContainText('ALB-01010 3.00 m² · ALB-01012 1.20 m²');
    await page.getByRole('button', { name: 'Guardar cambios' }).click();
    await expect(page.getByText('Plantilla guardada.')).toBeVisible();
    await capturar(page, '2-artefacto', acabados);
    await autorizarArtefacto(request, e.plantillaId);

    // 2. Dos muros en esquina, trazados con el artefacto.
    await page.reload();
    await pestanas.getByRole('tab', { name: /^Trazos/ }).click();
    const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
    const lienzo = page.getByRole('img', { name: 'Plano con sus trazos' });
    await barra.getByRole('button', { name: 'Línea', exact: true }).click();
    await page.getByRole('button', { name: '0.15 m' }).click();
    await page.getByRole('group', { name: 'Tipo de muro' }).getByRole('button', { name: 'Tabique' }).click();
    await page.getByLabel('Plantilla del muro nuevo').selectOption({ label: await etiquetaDeOpcion(page, e.nombre) });
    const c = await cajaEstable(page, lienzo);
    const trazos = async () => (await llamarApi<{ features: { id: string }[] }>(request, 'control', 'GET', `/planos/${e.planoId}/trazos`)).features;
    const punto = (fx: number, fy: number) => page.mouse.click(c.x + c.width * fx, c.y + c.height * fy);
    await punto(0.52, 0.8);
    await punto(0.8, 0.8);
    await expect.poll(async () => (await trazos()).length).toBe(1);
    await punto(0.8, 0.8);
    await punto(0.8, 0.95);
    await expect.poll(async () => (await trazos()).length).toBe(2);

    await barra.getByRole('button', { name: 'Seleccionar', exact: true }).click();
    await pulsarMarca(page, page.locator('.visor__trazo').first(), { fx: 0.4 });
    const delMuro = page.getByRole('group', { name: 'Acabados del muro' });
    const tarjetas = delMuro.locator('section[data-lado]');
    await expect(tarjetas).toHaveCount(2);
    const [a, b] = [tarjetas.nth(0), tarjetas.nth(1)];
    // Enfocar una tarjeta marca su lado en el plano: un lado y el otro no caen en el mismo sitio.
    await a.focus();
    const marca = page.getByTestId('cara-marcada');
    const enA = await marca.getAttribute('points');
    await b.focus();
    await expect(marca).not.toHaveAttribute('points', enA!);
    await expect(a.locator('[data-concepto="ACA-01010"]')).toContainText(CON_M2);
    await expect(b.locator('[data-concepto="ACA-01010"]')).toContainText(CON_M2);
    await capturar(page, '3-muro', delMuro);

    // 3. Cambiar una capa y una cara de este muro, y volver al artefacto.
    await a.getByRole('button', { name: /^Cambiar las capas/ }).click();
    await a.getByRole('button', { name: /^Quitar capa 3/ }).click();
    await expect(a).toContainText('Cambiada a mano.');
    await capturar(page, '4-muro-editando', a);
    await a.getByRole('button', { name: /^Cerrar la edición/ }).click();
    await expect(a.locator('[data-capa="Pintura Titan"]')).toHaveCount(0);
    await expect(b.locator('[data-capa="Pintura Titan"]')).toHaveCount(1);
    await b.getByRole('button', { name: 'Esta cara es fachada' }).click();
    await expect(b.locator('[data-concepto="ALB-01210"]')).toBeVisible();
    await a.getByRole('button', { name: 'Volver al artefacto' }).click();
    await b.getByRole('button', { name: 'Volver al artefacto' }).click();
    await expect(delMuro.getByText('Cambiada a mano.')).toHaveCount(0);
    await expect(a.locator('[data-capa="Pintura Titan"]')).toHaveCount(1);
    await expect(b.locator('[data-concepto="ALB-01210"]')).toHaveCount(0);

    // 4. En «Presupuesto»: el repello cabe en dos partidas; se elige una vez y sale en el artefacto.
    await page.reload();
    await pestanas.getByRole('tab', { name: /^Presupuesto/ }).click();
    const vistas = page.getByRole('tablist', { name: 'Vistas de los artefactos' });
    await vistas.getByRole('tab', { name: /^Sin sumar/ }).click();
    const porElegir = page.locator('[data-testid="partida-por-elegir"][data-concepto="ALB-01010"]');
    await expect(porElegir).toHaveCount(1);
    await expect(porElegir).toContainText('2 muros');
    await expect(porElegir).toContainText('CHIMENEA PB');
    await capturar(page, '5-elige-su-partida', porElegir);
    await porElegir.getByRole('button', { name: /ALBAÑILERÍAS PB/ }).click();
    await expect(porElegir).toHaveCount(0);
    await vistas.getByRole('tab', { name: 'En la obra' }).click();
    const artefacto = page.getByTestId('artefacto-en-la-obra').filter({ hasText: e.nombre });
    await artefacto.getByRole('button', { name: new RegExp(e.nombre) }).click();
    const repello = artefacto.locator('[data-capa="Repello"][data-concepto="ALB-01010"]');
    await expect(repello).toContainText('Interior');
    await expect(repello).toContainText(CON_M2);
    await expect(repello).toContainText('ALB-01010');
    await capturar(page, '6-en-la-obra', repello);
  });
});

/** El texto de la opción del artefacto en «Plantilla del muro nuevo» (trae su versión y su estado). */
async function etiquetaDeOpcion(page: Page, nombre: string): Promise<string> {
  const opcion = page.getByLabel('Plantilla del muro nuevo').locator('option', { hasText: nombre });
  await expect(opcion).toBeEnabled();
  return (await opcion.textContent())!.trim();
}
