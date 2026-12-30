import { execFileSync } from 'node:child_process';

import type { APIRequestContext, Locator, Page } from '@playwright/test';

import { entrarComo, expect, llamarApi, pulsarMarca, test } from '../infraestructura';

/**
 * El vano completo (A3), de punta a punta: se cargan las boquillas y marcos desde la herramienta Vano, Control de obra los valida, se colocan una puerta
 * interior y una ventana de fachada, cada una dice sus metros, la ventana pasa a «Sin marco», se quita y Ctrl+Z la devuelve como estaba.
 *
 * Rango de alto de castillo reservado: 46.0 (no crea castillos).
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
        tipo: 'concepto', clave, descripcion: `Concepto ${clave} del catálogo`, unidad_id: unidades.find((u) => u.clave === 'ml')!.id,
      })
    ).id;
  } catch {
    // Otra corrida lo creó a la vez.
    return (await buscar())!;
  }
}

/** Una obra con las partidas de boquillas y marcos, cada concepto en la suya. */
async function prepararObra(request: APIRequestContext) {
  const sufijo = (Date.now().toString(36) + Math.floor(Math.random() * 100)).toUpperCase();
  const ramas = [
    ['ALBAÑILERÍAS PB', 'ACA-01050'], ['OBRA GRIS PB', 'ACA-01060'], ['OBRA GRIS PB', 'ACA-07012'], ['ACABADOS FACHADAS', 'ACA-01052'],
    ['ACABADOS FACHADAS', 'ACA-01071'], ['OBRA GRIS FACHADA', 'ACA-07011'], ['SILICÓN FACHADA', 'ACA-08030'],
  ] as const;
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
    clave: `VAN-${sufijo}`.slice(0, 20),
  });
  await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/arbol/propio`);
  const [base] = await llamarApi<{ nivel_id: string; etapa_id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  const nodo = (cuerpo: Record<string, unknown>) => llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/arbol/nodos`, cuerpo);
  const raiz = await nodo({ tipo: 'nivel', nombre: 'BOQUILLAS' });
  const etapas = new Map<string, string>();
  for (const [rama, clave] of ramas) {
    const concepto = await asegurarConcepto(request, clave);
    const etapa = etapas.get(rama) ?? (await nodo({ tipo: 'etapa', parent_id: raiz.id, nombre: rama })).id;
    etapas.set(rama, etapa);
    const hoja = await nodo({ tipo: 'concepto', parent_id: etapa, concepto_id: concepto });
    const actividad = await llamarApi<{ id: string }>(request, 'residente', 'POST', '/actividades', {
      obra_id: obra.id, descripcion: `${rama} ${clave}`, orden_cambio: `OC-${sufijo}`, cant_base: '1', precio_unitario: '10', precio_destajo: '5',
      concepto_id: concepto, nivel_id: base!.nivel_id, etapa_id: base!.etapa_id,
    });
    ligarPartida(actividad.id, hoja.id);
  }
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Vanos', archivo_url: `planos/vanos-${sufijo}.dwg` });
  return { obraId: obra.id, planoId: plano.id };
}

/** Las pantallas en los tres anchos y los dos temas, solo si se piden. */
async function capturar(page: Page, que: string, mirar: Locator): Promise<void> {
  const carpeta = process.env.E2E_CAPTURAS;
  if (!carpeta) return;
  const antes = page.viewportSize()!;
  for (const ancho of [1440, 720, 390]) {
    await page.setViewportSize({ width: ancho, height: 1000 });
    for (const tema of ['claro', 'oscuro']) {
      await page.evaluate((t) => (document.documentElement.dataset.theme = t), tema);
      await mirar.scrollIntoViewIfNeeded();
      await page.screenshot({ path: `${carpeta}/${que}-${ancho}-${tema}.png`, animations: 'disabled' });
    }
  }
  await page.evaluate(() => (document.documentElement.dataset.theme = 'claro'));
  await page.setViewportSize(antes);
}

test.use({ deviceScaleFactor: 2 });

test.describe('Cuantificador · el vano completo', () => {
  test.setTimeout(240_000);

  test('cargar, validar, colocar una puerta interior y una ventana de fachada, ver sus metros, «Sin marco», quitar y deshacer', async ({ page, request }) => {
    const e = await prepararObra(request);
    await page.setViewportSize({ width: 1440, height: 1000 });
    page.on('dialog', (d) => void d.accept());

    // Dos muros y una losa: el de y = 0 queda dentro (interior por los dos lados) y el de y = 4, en su orilla (una cara da afuera).
    const muro = async (y: number) =>
      (
        await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${e.planoId}/red-de-muros/tramos`, {
          version_plano: 1, grosor_m: '0.15', alineacion: 'centro', enlaces: [], desde: { x: 0, y }, hasta: { x: 10, y },
        })
      ).trazo_id;
    const zona = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${e.planoId}/zonas-de-losa`, { nombre: 'Losa', altura_libre_m: '2.50', espesor_m: '0.12' });
    const interior = await muro(0);
    const fachada = await muro(4);
    const losa = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${e.planoId}/trazos`, {
      version_plano: 1, fuente: 'pdf', geometria_wkt: 'POLYGON((-1 -1, 11 -1, 11 4, -1 4, -1 -1))', enlaces: [],
    });
    await llamarApi(request, 'control', 'PUT', `/trazos/${losa.trazo_id}/losa`, { zona_id: zona.id });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.planoId}`);
    const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
    const lienzo = page.getByRole('img', { name: 'Plano con sus trazos' });
    await expect(lienzo).toBeVisible();
    await expect(page.locator('[data-trazo-id]')).toHaveCount(3);

    // --- 1. Cargar desde la herramienta Vano; queda por validar y se dice -------------------------------------------------------
    await page.keyboard.press('g');
    const opciones = page.getByRole('region', { name: 'Opciones del vano' });
    const lleva = opciones.getByTestId('lo-que-lleva-el-vano');
    await expect(lleva).toBeVisible();
    await expect(opciones.getByRole('button', { name: /^P-01/ })).toBeVisible();
    const cargar = lleva.getByRole('button', { name: 'Cargar boquillas y marcos' });
    const yaCargado = (await llamarApi<{ clave: string | null; clave_propuesta: string | null }[]>(request, 'control', 'GET', '/artefactos')).some(
      (a) => a.clave === 'VAN-01' || a.clave_propuesta === 'VAN-01',
    );
    if (!yaCargado) await cargar.click();
    await expect(lleva).toContainText('Boquillas y marco');

    // --- 2. Control de obra le pone clave y lo valida --------------------------------------------------------------------------
    const artefactos = await llamarApi<{ id: string; nombre: string; clave: string | null }[]>(request, 'control', 'GET', '/artefactos');
    const boquillas = artefactos.find((a) => a.nombre === 'Boquillas y marco')!;
    if (boquillas.clave === null) {
      await expect(lleva).toContainText('Mientras tanto se coloca sin él.');
      await capturar(page, '1-por-validar', lleva);
      await llamarApi(request, 'control', 'POST', '/artefactos/validaciones', { artefactos: [{ id: boquillas.id, clave: 'VAN-01' }], aceptar_avisos: true });
      await page.reload();
      await expect(lienzo).toBeVisible();
      await page.keyboard.press('g');
    }
    await expect(lleva.getByRole('button', { name: 'Marco solo en fachada' })).toHaveAttribute('aria-pressed', 'true');
    await expect(lleva).not.toContainText('Mientras tanto');
    await capturar(page, '2-al-colocar', lleva);

    // --- 3. Una puerta interior y una ventana de fachada ------------------------------------------------------------------------
    await pulsarMarca(page, page.locator(`[data-trazo-id="${interior}"]`), { fx: 0.4 });
    await expect(page.locator('[data-vano-id]')).toHaveCount(1);
    await opciones.getByRole('button', { name: 'Ventana', exact: true }).click();
    await expect(opciones.getByRole('button', { name: /^V-01/ })).toBeVisible();
    await pulsarMarca(page, page.locator(`[data-trazo-id="${fachada}"]`), { fx: 0.6 });
    await expect(page.locator('[data-vano-id]')).toHaveCount(2);

    // Colocar se deshace y se rehace.
    await page.keyboard.press('Escape');
    await page.keyboard.press('Control+z');
    await expect(page.locator('[data-vano-id]')).toHaveCount(1);
    await page.keyboard.press('Control+y');
    await expect(page.locator('[data-vano-id]')).toHaveCount(2);

    // --- 4. Cada una dice a qué cara da y cuánto mide ---------------------------------------------------------------------------
    await barra.getByRole('button', { name: 'Seleccionar', exact: true }).click();
    const vanos = page.locator('[data-vano-id] .visor__vano-zona');
    const panel = page.getByTestId('vano-elegido');
    const puesto = panel.getByTestId('artefacto-colocado');
    const elemento = (nombre: string) => puesto.locator('label.artefacto-puesto__elemento, label').filter({ hasText: nombre });
    const elegir = async (tipo: 'Puerta' | 'Ventana') => {
      for (let i = 0; i < 2; i++) {
        await pulsarMarca(page, vanos.nth(i));
        await expect(panel).toBeVisible();
        if ((await panel.getByText(tipo, { exact: true }).count()) > 0) return;
      }
      throw new Error(`No se encontró la ${tipo.toLowerCase()} en el plano`);
    };
    await elegir('Puerta');
    await expect(puesto.getByTestId('caras-del-vano')).toContainText('Da a: interior');
    await expect(elemento('Boquilla gruesa interior')).toContainText('5.10 ml');
    await expect(puesto).not.toContainText('Boquilla gruesa de fachada');
    await expect(panel.getByTestId('donde-cuenta')).toHaveCount(1);
    await capturar(page, '3-puerta-interior', puesto);

    await elegir('Ventana');
    await expect(puesto.getByTestId('caras-del-vano')).toContainText('Da a: interior y fachada');
    await expect(elemento('Marco de cantera de fachada')).toContainText('4.80 ml');
    await expect(elemento('Boquilla gruesa de fachada')).toContainText('4.80 ml');
    await capturar(page, '4-ventana-de-fachada', puesto);

    // --- 5. «Sin marco», y deshacerlo y rehacerlo -----------------------------------------------------------------------------------
    const marco = elemento('Marco de cantera de fachada');
    await puesto.getByLabel('Tipo').selectOption('sin_marco');
    await expect(marco).not.toContainText('4.80');
    await expect(elemento('Boquilla gruesa de fachada')).toContainText('4.80 ml');
    await page.keyboard.press('Control+z');
    await expect(marco).toContainText('4.80 ml');
    await page.keyboard.press('Control+y');
    await expect(marco).not.toContainText('4.80');

    // --- 6. Quitar el vano y deshacer lo devuelve con su artefacto y su tipo ------------------------------------------------------
    await panel.getByRole('button', { name: 'Quitar el vano' }).click();
    await expect(page.locator('[data-vano-id]')).toHaveCount(1);
    await page.keyboard.press('Control+z');
    await expect(page.locator('[data-vano-id]')).toHaveCount(2);
    await elegir('Ventana');
    await expect(puesto.getByLabel('Tipo')).toHaveValue('sin_marco');
    await expect(elemento('Boquilla gruesa de fachada')).toContainText('4.80 ml');
    await expect(marco).not.toContainText('4.80');
    await capturar(page, '5-sin-marco', puesto);

    // --- 7. Uno que ya estaba sin artefacto se le pone desde la herramienta, y deshacer lo deja como estaba --------------------------
    await llamarApi(request, 'control', 'POST', `/trazos/${interior}/vanos`, { clave: 'P-01', tipo: 'puerta', ancho_m: '0.9', alto_m: '2.1', posicion_m: '8', sin_artefacto: true });
    const conArtefacto = async () => (await llamarApi<unknown[]>(request, 'control', 'GET', `/planos/${e.planoId}/artefactos`)).length;
    const antes = await conArtefacto();
    await page.reload();
    await expect(lienzo).toBeVisible();
    await page.keyboard.press('g');
    await lleva.getByRole('button', { name: 'Ponerlo en el vano que ya está' }).click();
    await expect.poll(conArtefacto).toBe(antes + 1);
    await expect(lleva.getByRole('button', { name: /que ya está/ })).toHaveCount(0);
    await page.keyboard.press('Escape');
    await page.keyboard.press('Control+z');
    await expect.poll(conArtefacto).toBe(antes);
    // En el plano no hay una marca por cada vano.
    await expect(page.getByTestId('marca-de-artefacto')).toHaveCount(0);

    // --- 8. En el editor, cada elemento dice su cara y sus lados ---------------------------------------------------------------------
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Artefacto/ }).click();
    await page.getByText('Boquillas y marco', { exact: true }).first().click();
    const editor = page.getByTestId('editor-de-artefacto');
    await expect(editor.getByTestId('total-del-artefacto').first()).toContainText('Marco solo en fachada');
    await editor.getByRole('button', { name: 'Más de Boquilla gruesa interior' }).click();
    await expect(editor.getByLabel('Cara de Boquilla gruesa interior')).toHaveValue('interior');
    await expect(editor.getByLabel('Lados de Boquilla gruesa interior')).toHaveValue('');
    await capturar(page, '6-editor', editor.getByTestId('mas-del-elemento'));
    await capturar(page, '7-costo', editor.getByTestId('total-del-artefacto').last());
  });
});
