import { execFileSync } from 'node:child_process';

import type { APIRequestContext, Locator, Page } from '@playwright/test';

import { crearArtefactoAutorizado, entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * Cada cosa en su partida (A1f), de punta a punta, con un presupuesto por capítulos como el real:
 *  1. Una puerta y un piso en cada planta caen solos en su partida (la única de las puertas; la de piso, por la planta de la rama).
 *  2. La ventana cabe en dos partidas de su planta: no cuenta, el panel de la ventana y «Sin sumar» dicen lo mismo, se elige y aparece en el árbol.
 *  3. El panel del espacio dice en qué partida cuenta su piso.
 *
 * Rango de alto de castillo reservado: 41.0 (sus muros son de tabique: no crea castillos).
 * Con `E2E_CAPTURAS=<carpeta>` guarda las pantallas en 1440, 720 y 390, en claro y oscuro.
 */

/** Liga la partida a su nodo del árbol, como nacen las de una obra generada (`POST /actividades` no la liga). */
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
  const sufijo = (Date.now().toString(36) + Math.floor(Math.random() * 100)).toUpperCase();
  const ids = {
    puerta: await asegurarConcepto(request, 'CAR-02020', 'pza'),
    piso: await asegurarConcepto(request, 'ACA-02010', 'm2'),
    ventana: await asegurarConcepto(request, 'CAN-01', 'pza'),
  };
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
    clave: `PAR-${sufijo}`.slice(0, 20),
  });
  await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/arbol/propio`);
  const [base] = await llamarApi<{ nivel_id: string; etapa_id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  const nodo = (cuerpo: Record<string, unknown>) => llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/arbol/nodos`, cuerpo);
  const partidas = new Map<string, string>();
  const capitulo = async (nombre: string, ramas: readonly (readonly [string, string])[]) => {
    const raiz = await nodo({ tipo: 'nivel', nombre });
    for (const [rama, concepto] of ramas) {
      const etapa = await nodo({ tipo: 'etapa', parent_id: raiz.id, nombre: rama });
      const hoja = await nodo({ tipo: 'concepto', parent_id: etapa.id, concepto_id: concepto });
      const actividad = await llamarApi<{ id: string }>(request, 'residente', 'POST', '/actividades', {
        obra_id: obra.id, descripcion: rama, orden_cambio: `OC-${sufijo}`, cant_base: '1', precio_unitario: '10', precio_destajo: '5',
        concepto_id: concepto, nivel_id: base!.nivel_id, etapa_id: base!.etapa_id,
      });
      ligarPartida(actividad.id, hoja.id);
      partidas.set(rama, actividad.id);
    }
  };
  await capitulo('CARPINTERÍA', [['CARPINTERÍA PUERTAS', ids.puerta]]);
  await capitulo('ACABADOS', [['ACABADOS PB', ids.piso], ['ACABADOS PA', ids.piso]]);
  // Las dos son de planta baja: la ventana de abajo queda en duda.
  await capitulo('CANCELERÍA', [['CANCELERÍA PB', ids.ventana], ['TERRAZA PB', ids.ventana]]);

  const plantilla = await crearArtefactoAutorizado<{ id: string }>(request, {
    nombre: `Muro ${sufijo}`, tipo: 'tabique', material: 'tabique_rojo', ubicacion: 'interior', partes: [], elementos: [],
  });
  const tipo = await llamarApi<{ clave: string }>(request, 'control', 'POST', '/tipos-de-espacio', { nombre: `Cuarto ${sufijo}`.slice(0, 40), piso_concepto_id: ids.piso });

  const catalogo = (await llamarApi<{ catalogo: { id: string; clave: string }[] }>(request, 'control', 'GET', `/obras/${obra.id}/niveles-de-piso-a-techo`)).catalogo;
  const hojas: { planoId: string; muros: string[] }[] = [];
  // La semilla solo trae la planta baja: la alta es propia de esta corrida (una clave de código se lee por su nombre: «PA»).
  const alta = await llamarApi<{ id: string }>(request, 'control', 'POST', '/niveles', { clave: `NIV-${(Date.now() % 900_000) + Math.floor(Math.random() * 100_000)}`, descripcion: 'PLANTA ALTA' });
  for (const [i, [clave, nivelDelCatalogo]] of ([['PB', catalogo.find((c) => c.clave === 'PB')!.id], ['PA', alta.id]] as const).entries()) {
    const nivel = await llamarApi<{ id: string }>(request, 'control', 'PUT', `/obras/${obra.id}/niveles/${nivelDelCatalogo}`, {
      tipo: 'planta', cota_piso_m: String(i * 3.25), altura_entrepiso_m: '3.25', espesor_losa_m: '0.25',
    });
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: `${clave} ${sufijo}`, archivo_url: `planos/par-${clave}-${sufijo}.dwg` });
    await llamarApi(request, 'control', 'PUT', `/planos/${plano.id}/nivel`, { nivel_de_obra_id: nivel.id });
    const esquinas = [[0, 0], [6, 0], [6, 4], [0, 4]] as const;
    const muros: string[] = [];
    for (let j = 0; j < 4; j++) {
      const [a, b] = [esquinas[j]!, esquinas[(j + 1) % 4]!];
      const t = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/red-de-muros/tramos`, {
        version_plano: 1, grosor_m: '0.15', alineacion: 'centro', enlaces: [], muro_plantilla_id: plantilla.id, desde: { x: a[0], y: a[1] }, hasta: { x: b[0], y: b[1] },
      });
      muros.push(t.trazo_id);
    }
    const { recintos } = await llamarApi<{ recintos: { firma: string }[] }>(request, 'control', 'GET', `/planos/${plano.id}/recintos?version_plano=1`);
    await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/recintos/confirmar`, { version_plano: 1, firma: recintos[0]!.firma, nombre: `Cuarto ${clave}`, tipo: tipo.clave });
    hojas.push({ planoId: plano.id, muros });
  }
  const vano = (muro: string, clase: 'puerta' | 'ventana', concepto: string) =>
    llamarApi<{ vano_id: string }>(request, 'control', 'POST', `/trazos/${muro}/vanos`, {
      clave: clase === 'puerta' ? 'P-1' : 'V-1', tipo: clase, ancho_m: '0.9', alto_m: clase === 'puerta' ? '2.1' : '1.2', antepecho_m: clase === 'puerta' ? '0' : '0.9',
      piezas: 1, posicion_m: '2', concepto_id: concepto,
    });
  for (const hoja of hojas) await vano(hoja.muros[0]!, 'puerta', ids.puerta);
  const ventana = await vano(hojas[0]!.muros[2]!, 'ventana', ids.ventana);
  return { obraId: obra.id, pb: hojas[0]!.planoId, ventana: ventana.vano_id, partidas };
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

test.describe('Cuantificador · cada cosa en su partida', () => {
  test.setTimeout(240_000);

  test('puertas y pisos de dos plantas caen solos; lo que está en duda se elige y aparece en el árbol', async ({ page, request }) => {
    const e = await prepararEscena(request);
    await llamarApi(request, 'control', 'POST', `/obras/${e.obraId}/tomas/sincronizar`);
    const medido = async () => {
      const filas = await llamarApi<{ nodo_id: string; cantidad_medida: string | number | null }[]>(request, 'control', 'GET', `/obras/${e.obraId}/cuantificacion`);
      return (rama: string) => Number(filas.find((f) => f.nodo_id === e.partidas.get(rama))?.cantidad_medida ?? 0);
    };
    const antes = await medido();
    expect(antes('CARPINTERÍA PUERTAS')).toBe(2);
    expect(antes('ACABADOS PB')).toBeGreaterThan(0);
    expect(antes('ACABADOS PA')).toBeGreaterThan(0);
    expect(antes('CANCELERÍA PB') + antes('TERRAZA PB')).toBe(0);

    await page.setViewportSize({ width: 1440, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.pb}`);

    // La ventana dice por qué no cuenta, con las dos partidas entre las que está la duda.
    await page.locator(`[data-vano-id="${e.ventana}"] .visor__vano-zona`).click({ force: true });
    const delVano = page.getByTestId('vano-elegido').getByTestId('donde-cuenta');
    await expect(delVano.locator('[data-concepto="CAN-01"]')).toHaveAttribute('data-cuenta', 'false');
    await expect(delVano).toContainText('TERRAZA PB');
    await capturar(page, '1-ventana-en-duda', delVano);

    // «Sin sumar» dice lo mismo, y ahí se elige.
    const vistas = page.getByRole('tablist', { name: 'Vistas de los artefactos' });
    await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.pb}`);
    await vistas.getByRole('tab', { name: /^Sin sumar/ }).click();
    const porElegir = page.locator('[data-testid="partida-por-elegir"][data-concepto="CAN-01"]');
    await expect(porElegir).toContainText('CAN-01 · 1 ventana');
    await expect(porElegir).toContainText('TERRAZA PB');
    await capturar(page, '2-sin-sumar', porElegir);
    await porElegir.getByRole('button', { name: /TERRAZA/ }).click();
    await expect(porElegir).toHaveCount(0);
    await expect.poll(async () => (await medido())('TERRAZA PB')).toBe(1);
    const enElArbol = page
      .getByTestId('fila-del-concepto')
      .filter({ has: page.getByRole('button', { name: /TERRAZA PB/ }) })
      .locator('.arbol__cantidad');
    await expect(enElArbol).toHaveText('1.00');
    await capturar(page, '3-en-el-arbol', enElArbol);

    // El panel de la ventana ya dice dónde cuenta.
    await page.locator(`[data-vano-id="${e.ventana}"] .visor__vano-zona`).click({ force: true });
    await expect(delVano.locator('[data-concepto="CAN-01"]')).toContainText('cuenta en CANCELERÍA › TERRAZA PB');
    await capturar(page, '4-ventana-elegida', delVano);

    // Y el espacio, dónde cuenta su piso.
    await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.pb}`);
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    await page.getByRole('button', { name: 'Dónde cuenta Cuarto PB' }).click();
    const delEspacio = page.getByTestId('espacios-de-la-obra').getByTestId('donde-cuenta');
    await expect(delEspacio.locator('[data-concepto="ACA-02010"]')).toContainText('cuenta en ACABADOS › ACABADOS PB');
    await capturar(page, '5-espacio', delEspacio);
  });
});
