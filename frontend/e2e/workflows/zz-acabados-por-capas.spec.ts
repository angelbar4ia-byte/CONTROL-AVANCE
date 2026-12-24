import { execFileSync } from 'node:child_process';

import type { APIRequestContext, Locator, Page } from '@playwright/test';

import { autorizarArtefacto, cajaEstable, entrarComo, expect, llamarApi, pulsarMarca, test } from '../infraestructura';

/**
 * Los acabados del muro por capas (A1e), de punta a punta:
 *  1. Poner las capas de la casa → artefacto con capas en sus dos caras → autorizarlo.
 *  2. Trazar dos muros en esquina → ver los m² de cada cara, con su lado marcado en el plano.
 *  3. Cambiar una capa y una cara en un muro → «Volver al artefacto».
 *  4. Elegir la partida de un concepto que cabe en dos → verlo en «Presupuesto» → quitarla y volver a elegirla.
 *  5. Versión nueva del artefacto con otra capa → «Actualizar los N de esta hoja» → los m² de los dos muros cambian.
 *
 * Rango de alto de castillo reservado: 40.0 (sus muros son de tabique: no crea castillos).
 * Con `E2E_CAPTURAS=<carpeta>` guarda las pantallas en 1440, 720 y 390, en claro y oscuro.
 */

const CONCEPTOS = [
  'ALB-01010', 'ALB-01012', 'ALB-01210', 'ALB-01212', 'ACA-01010', 'ACA-01020', 'ACA-20011', 'ACA-20020', 'ACA-03025', 'ACA-03047',
  'ACA-30010', 'ACA-30011', 'ACA-30012', 'ACA-30031', 'ACA-30032', 'ACA-20012', 'ACA-05010', 'ACA-02050', 'ACA-10010',
] as const;
const CON_M2 = /\d+\.\d{2} m²/;
/** La cantidad como la escribe el árbol, con separador de miles. */
const CON_M2_SIN_UNIDAD = /^[\d,]+\.\d{2}$/;

/**
 * Liga la partida a su nodo del árbol, como nacen las de una obra generada (`POST /actividades` no la liga y sin eso no se puede elegir en cuál
 * cuenta). Igual que la prueba de integración del servidor, va directo a la base, que aquí es la misma de la auth falsa.
 */
function ligarPartida(actividadId: string, nodoId: string): void {
  execFileSync('psql', [process.env.DATABASE_URL!, '-v', 'ON_ERROR_STOP=1', '-qc', `update actividad set prototipo_nodo_id = '${nodoId}' where id = '${actividadId}'`]);
}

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
      const nodo = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/arbol/nodos`, { tipo: 'concepto', parent_id: etapa.id, concepto_id: ids.get(clave) });
      const actividad = await llamarApi<{ id: string }>(request, 'residente', 'POST', '/actividades', {
        obra_id: obra.id, descripcion: `${nombre} ${clave}`, orden_cambio: `OC-${sufijo}`, cant_base: '1', precio_unitario: '10', precio_destajo: '5',
        concepto_id: ids.get(clave), nivel_id: base!.nivel_id, etapa_id: base!.etapa_id,
      });
      ligarPartida(actividad.id, nodo.id);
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
    // La banda de arriba de 3.00 m no toca a estos muros: no sale.
    await expect(delMuro.locator('[data-concepto="ALB-01012"]')).toHaveCount(0);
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

    // 4. El repello cabe en dos partidas: desde el muro se va a elegirla, una vez para toda la obra.
    await a.getByRole('button', { name: 'Elige su partida de ALB-01010' }).click();
    const vistas = page.getByRole('tablist', { name: 'Vistas de los artefactos' });
    await expect(vistas.getByRole('tab', { name: /^Sin sumar/ })).toHaveAttribute('aria-selected', 'true');
    const porElegir = page.locator('[data-testid="partida-por-elegir"][data-concepto="ALB-01010"]');
    await expect(porElegir).toHaveCount(1);
    await expect(porElegir).toContainText('2 muros');
    await expect(porElegir).toContainText('CHIMENEA PB');
    // En el árbol, lo que pone el artefacto ya cuenta como medido; el repello espera su partida.
    const enElArbol = page
      .getByTestId('fila-del-concepto')
      .filter({ has: page.getByRole('button', { name: 'ALB-01010 · ALBAÑILERÍAS PB ALB-01010', exact: true }) })
      .locator('.arbol__cantidad');
    const resumenDePartes = page.getByTestId('partes-del-presupuesto');
    await expect(enElArbol).toHaveText('Sin medir');
    await expect(resumenDePartes).toContainText('3 suben');
    await capturar(page, '5-elige-su-partida', porElegir);
    await porElegir.getByRole('button', { name: /ALBAÑILERÍAS PB/ }).click();
    await expect(porElegir).toHaveCount(0);
    const elegidas = page.getByRole('list', { name: 'Partidas elegidas' });
    await expect(elegidas).toContainText('ALB-01010');
    await expect(vistas.getByRole('tab', { name: 'Sin sumar (0)' })).toBeVisible();
    await expect(enElArbol).toHaveText(CON_M2_SIN_UNIDAD);
    await expect(resumenDePartes).toContainText('4 suben');
    await capturar(page, '6-partidas-elegidas', elegidas);
    const artefacto = page.getByTestId('artefacto-en-la-obra').filter({ hasText: e.nombre });
    const repello = artefacto.locator('[data-capa="Repello"][data-concepto="ALB-01010"]');
    await vistas.getByRole('tab', { name: 'En la obra' }).click();
    await artefacto.getByRole('button', { name: new RegExp(e.nombre) }).click();
    await expect(repello).toContainText('Interior');
    await expect(repello).toContainText(CON_M2);
    await capturar(page, '7-en-la-obra', repello);
    // Quitar la elección la devuelve a las pendientes; se vuelve a elegir.
    await vistas.getByRole('tab', { name: /^Sin sumar/ }).click();
    await elegidas.getByRole('button', { name: /^Quitar la partida de ALB-01010/ }).click();
    await expect(porElegir).toHaveCount(1);
    await expect(elegidas).toHaveCount(0);
    await expect(resumenDePartes).toContainText('3 suben');
    await expect(enElArbol).toHaveText('Sin medir');
    await porElegir.getByRole('button', { name: /ALBAÑILERÍAS PB/ }).click();
    await expect(porElegir).toHaveCount(0);

    // 5. Versión 2 del artefacto, con otra pintura: los muros de la hoja se actualizan de un clic.
    const m2DeLosMuros = async (clave: string) => {
      const salida: number[] = [];
      for (const t of await trazos()) {
        const muro = await llamarApi<{ lados: { renglones: { clave: string; m2: string | null }[] }[] }>(request, 'control', 'GET', `/trazos/${t.id}/muro/capas`);
        salida.push(muro.lados.flatMap((l) => l.renglones).filter((r) => r.clave === clave).reduce((suma, r) => suma + Number(r.m2 ?? 0), 0));
      }
      return salida;
    };
    for (const m2 of await m2DeLosMuros('ACA-03025')) expect(m2).toBeGreaterThan(0);
    expect(await m2DeLosMuros('ACA-30010')).toEqual([0, 0]);
    await pestanas.getByRole('tab', { name: /^Artefacto/ }).click();
    await page.getByRole('navigation', { name: 'Plantillas de muro' }).getByRole('button', { name: new RegExp(e.nombre) }).click();
    await interior.getByRole('combobox', { name: 'Capa 3 de interior' }).selectOption({ label: 'Pintura Comex' });
    await page.getByRole('button', { name: 'Guardar cambios' }).click();
    await expect(page.getByText(/Nació la versión 2/)).toBeVisible();
    const versiones = await llamarApi<{ id: string; nombre: string; version: number }[]>(request, 'control', 'GET', '/muro-plantillas');
    await autorizarArtefacto(request, versiones.find((p) => p.nombre === e.nombre && p.version === 2)!.id);
    await page.reload();
    await pestanas.getByRole('tab', { name: /^Trazos/ }).click();
    await barra.getByRole('button', { name: 'Seleccionar', exact: true }).click();
    await pulsarMarca(page, page.locator('.visor__trazo').first(), { fx: 0.4 });
    await page.getByRole('button', { name: 'Actualizar los 2 de esta hoja' }).click();
    const confirmar = page.getByRole('group', { name: 'Actualizar los muros de la hoja' });
    await expect(confirmar).toContainText('Pintura Comex');
    await capturar(page, '8-actualizar', confirmar);
    await confirmar.getByRole('button', { name: 'Confirmar' }).click();
    await expect(page.getByTestId('version-nueva-de-plantilla')).toHaveCount(0);
    for (const m2 of await m2DeLosMuros('ACA-30010')) expect(m2).toBeGreaterThan(0);
    expect(await m2DeLosMuros('ACA-03025')).toEqual([0, 0]);
    await expect(delMuro.locator('[data-capa="Pintura Comex"]')).toHaveCount(2);
  });
});

/** El texto de la opción del artefacto en «Plantilla del muro nuevo» (trae su versión y su estado). */
async function etiquetaDeOpcion(page: Page, nombre: string): Promise<string> {
  const opcion = page.getByLabel('Plantilla del muro nuevo').locator('option', { hasText: nombre });
  await expect(opcion).toBeEnabled();
  return (await opcion.textContent())!.trim();
}
