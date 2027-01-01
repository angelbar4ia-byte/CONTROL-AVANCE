import { readFile } from 'node:fs/promises';

import type { APIRequestContext, Page } from '@playwright/test';
import { getDocument } from 'pdfjs-dist/legacy/build/pdf.mjs';

import { altoPropio, calibrarUnoAUno, crearArtefactoAutorizado, entrarComo, expect, llamarApi, medidasPropias, test } from '../infraestructura';

/**
 * Las láminas de acabados, agua y drenaje junto con las de albañilería y vanos: las cinco en un PDF, y la que no tiene nada en la hoja sale apagada con su
 * motivo.
 *
 * Rango de alto de castillo reservado: 51.0.
 */

async function prepararCasa(request: APIRequestContext, conAgua: boolean) {
  const sufijo = (Date.now().toString(36) + Math.floor(Math.random() * 100)).toUpperCase();
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
  await llamarApi(request, 'control', 'POST', '/semilla-de-confinado');
  await llamarApi(request, 'control', 'POST', '/semilla-de-capas');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
    clave: `LAI-${sufijo}`.slice(0, 20),
  });
  await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/arbol/propio`);
  const [base] = await llamarApi<{ nivel_id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  const nivel = await llamarApi<{ id: string }>(request, 'control', 'PUT', `/obras/${obra.id}/niveles/${base!.nivel_id}`, { tipo: 'planta', cota_piso_m: '0', espesor_losa_m: '0.12' });
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: `Planta baja ${sufijo}`, archivo_url: `planos/lai-${sufijo}.dwg` });
  await llamarApi(request, 'control', 'PUT', `/planos/${plano.id}/nivel`, { nivel_de_obra_id: nivel.id });
  await calibrarUnoAUno(request, plano.id);

  const { a: ancho, b: extraAlto } = medidasPropias();
  const castillo = `K-${sufijo.slice(-6)}`;
  await llamarApi(request, 'control', 'POST', '/elementos-parametricos', {
    clave: castillo, nombre: `Castillo ${castillo}`, tipo: 'castillo', parametros: { largo: 0.15, ancho: 0.15 + ancho / 1000, alto: altoPropio(51) + extraAlto },
  });
  const capas = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/capas-de-acabado');
  const pila = ['Repello', 'Fina'].map((nombre) => ({ capa_id: capas.find((c) => c.nombre === nombre)!.id }));
  const plantilla = await crearArtefactoAutorizado<{ id: string }>(request, {
    nombre: `Tabique con acabados ${sufijo}`, clave: `LAI-${sufijo}`.slice(0, 40), tipo: 'confinado', material: 'tabique_rojo', ubicacion: 'interior',
    partes: [{ nombre: 'Cuerpo', desde_m: '0', hasta_m: '2.7', rol: 'cuerpo' }], elementos: [{ ref: castillo, regla: 'separacion', sep_m: '3' }],
    capas: { interior: pila, fachada: pila },
  });
  const zona = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre: 'Losa', altura_libre_m: '2.70', espesor_m: '0.12' });
  const muro = async (a: [number, number], b: [number, number]) =>
    (
      await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/red-de-muros/tramos`, {
        version_plano: 1, desde: { x: a[0], y: a[1] }, hasta: { x: b[0], y: b[1] }, grosor_m: '0.15', alineacion: 'centro', muro_plantilla_id: plantilla.id, enlaces: [],
      })
    ).trazo_id;
  const norte = await muro([0, 0], [6, 0]);
  await muro([6, 0], [6, 5]);
  await muro([6, 5], [0, 5]);
  await muro([0, 5], [0, 0]);
  await muro([3, 0], [3, 5]);
  await llamarApi(request, 'control', 'POST', `/trazos/${norte}/vanos`, { clave: `V-${sufijo.slice(-6)}`, tipo: 'ventana', ancho_m: '1.2', alto_m: '1.2', antepecho_m: '0.9', posicion_m: '1.5' });
  const vista = await llamarApi<{ recintos: { firma: string; centroide: [number, number] }[] }>(request, 'control', 'GET', `/planos/${plano.id}/recintos?version_plano=1`);
  for (const r of vista.recintos) {
    await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/recintos/confirmar`, { firma: r.firma, nombre: r.centroide[0] < 3 ? 'Cocina' : 'Estancia' });
  }

  if (conAgua) {
    for (const [elemento_clave, geometria_wkt, mas] of [
      ['REC-HID', 'LINESTRING(0.5 4.5, 0.5 0.5, 2.5 0.5)', { diametro: '1/2', servicio_de_agua: 'fria' }],
      ['REC-SAN', 'LINESTRING(1.5 1, 1.5 4.5)', { diametro: '2' }],
    ] as const) {
      const trazo = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt, enlaces: [] });
      await llamarApi(request, 'control', 'POST', `/zonas-de-losa/${zona.id}/instalaciones-hidrosanitarias`, { elemento_clave, trazo_id: trazo.trazo_id, ...mas });
    }
  }
  return { obraId: obra.id, planoId: plano.id };
}

async function abrir(page: Page, casa: { obraId: string; planoId: string }) {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await entrarComo(page, 'control');
  await page.goto(`/cuantificador?obra=${casa.obraId}&plano=${casa.planoId}`);
  await page.getByRole('button', { name: 'Láminas', exact: true }).click();
  const ventana = page.getByRole('dialog', { name: 'Láminas' });
  await expect(ventana.getByLabel(/^Vista previa de ALB-\d+/).first().locator('svg')).toBeVisible();
  return ventana;
}

test.describe('Cuantificador · láminas de acabados e instalaciones', () => {
  test.setTimeout(120_000);

  test('las cinco salen en un PDF con su clave y la eléctrica queda apagada', async ({ page, request }) => {
    const ventana = await abrir(page, await prepararCasa(request, true));
    await expect(ventana.getByRole('checkbox', { name: 'Eléctrica (ELE)' })).toBeDisabled();
    await expect(ventana.getByText('La eléctrica llega con los circuitos.')).toBeVisible();
    for (const clave of ['ACA', 'HID', 'SAN']) await expect(ventana.getByLabel(new RegExp(`^Vista previa de ${clave}-\\d+`)).first().locator('svg')).toBeVisible();
    const [descarga] = await Promise.all([page.waitForEvent('download'), ventana.getByRole('button', { name: 'Descargar PDF' }).click()]);
    const ruta = test.info().outputPath('cinco.pdf');
    await descarga.saveAs(ruta);

    const pdf = await getDocument({ data: new Uint8Array(await readFile(ruta)) }).promise;
    expect(pdf.numPages).toBe(5);
    const claves: string[] = [];
    for (let i = 1; i <= pdf.numPages; i += 1) {
      const contenido = await (await pdf.getPage(i)).getTextContent();
      claves.push(...contenido.items.flatMap((t) => ('str' in t && /^[A-Z]{3}-\d{2}$/.test(t.str) ? [t.str] : [])));
    }
    expect(claves).toEqual(['ALB-01', 'VAN-01', 'ACA-01', 'HID-01', 'SAN-01']);
  });

  test('sin agua ni drenaje en la hoja, sus láminas salen apagadas y dicen por qué', async ({ page, request }) => {
    const ventana = await abrir(page, await prepararCasa(request, false));
    await expect(ventana.getByRole('checkbox', { name: 'Hidráulica (HID)' })).toBeDisabled();
    await expect(ventana.getByRole('checkbox', { name: 'Sanitaria (SAN)' })).toBeDisabled();
    await expect(ventana.getByText('No hay muebles de agua ni tubería de agua en esta hoja')).toBeVisible();
  });
});
