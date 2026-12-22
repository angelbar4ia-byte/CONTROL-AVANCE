import type { APIRequestContext, Page } from '@playwright/test';

import { cajaEstable, entrarComo, expect, llamarApi, test, type Rol, crearArtefactoAutorizado } from '../infraestructura';

/**
 * Presupuesto como catálogo guía para cuantificar (P1).
 *  1. La pestaña Presupuesto es una tabla de conceptos (clave · descripción · unidad · cantidad); doble clic abre las matrices del concepto.
 *  2. Medir con el concepto elegido (vía 1): el trazo queda ligado a ese concepto.
 *  3. Sin concepto al trazar: «crear concepto» manda una SOLICITUD a la bandeja de Control (no entra al catálogo); se mide con la clave
 *     provisional y, al autorizar, lo medido sigue ahí con la clave definitiva.
 *  4. Sin concepto: «elegir uno existente» busca en el catálogo COMPLETO (no solo lo que ya está en la obra) y le pone su partida; ponerlo en la obra
 *     es de Control y Costos (P4), por eso lo hace Costos; los demás roles ven la explicación (zz-catalogo-decisiones).
 *  5. El panel derecho lista los artefactos; elegir uno deja «Trazando con» en la paleta Construir, que el panel de opciones no tapa
 *     ni a 1280 ni a 1024 px.
 */

interface Escena {
  readonly obraId: string;
  readonly planoId: string;
  readonly sufijo: string;
}

async function prepararObra(request: APIRequestContext, etiqueta: string): Promise<Escena> {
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
    nombre: `Guía ${sufijo}`,
    archivo_url: `planos/guia-${sufijo}.dwg`,
  });
  return { obraId: obra.id, planoId: plano.id, sufijo };
}

async function abrir(page: Page, rol: Rol, e: Escena, ancho = 1280): Promise<void> {
  await page.setViewportSize({ width: ancho, height: 900 });
  await entrarComo(page, rol);
  await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.planoId}`);
}

async function trazarLineaSimple(page: Page): Promise<void> {
  const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
  await barra.getByRole('button', { name: 'Línea', exact: true }).click();
  // El panel de opciones tapa la izquierda del lienzo: los clics van a la derecha.
  const c = await cajaEstable(page, page.getByRole('img', { name: 'Plano con sus trazos' }));
  await page.mouse.click(c.x + c.width * 0.74, c.y + c.height * 0.8);
  await page.mouse.click(c.x + c.width * 0.92, c.y + c.height * 0.8);
}

const trazosDe = (request: APIRequestContext, planoId: string) =>
  llamarApi<{ features: { properties: { enlaces: { nodo_id: string; vigente: boolean }[] } }[] }>(request, 'control', 'GET', `/planos/${planoId}/trazos`);

test.describe('Cuantificador · presupuesto como catálogo guía', () => {
  test.setTimeout(150_000);

  test('la tabla trae sus cuatro columnas y el doble clic abre las matrices', async ({ page, request }) => {
    const e = await prepararObra(request, 'PGT');
    await abrir(page, 'control', e);
    const arbol = page.getByRole('tree', { name: 'Árbol de la cuantificación' });
    await expect(arbol).toBeVisible();
    const encabezado = page.locator('.arbol__encabezado');
    for (const columna of ['Clave', 'Descripción', 'Unidad', 'Cantidad']) await expect(encabezado).toContainText(columna);
    // Los niveles vienen contraídos o abiertos según la obra: se abre todo para ver las filas de concepto.
    const expandir = page.getByRole('button', { name: 'Expandir todo el árbol' });
    if (await expandir.isVisible()) await expandir.click();
    const fila = page.getByTestId('fila-del-concepto').first();
    await expect(fila).toBeVisible();
    await expect(fila.locator('.arbol__clave')).not.toHaveText('');
    await expect(fila.locator('.arbol__unidad')).toBeVisible();
    await expect(fila.locator('.arbol__cantidad')).toBeVisible();
    const matrices = fila.getByRole('button', { name: /^Matrices de / });
    await expect(matrices).toHaveAttribute('aria-expanded', 'false');
    await fila.locator('.arbol__activar').dblclick();
    await expect(matrices).toHaveAttribute('aria-expanded', 'true');
  });

  test('medir con el concepto elegido liga el trazo a ese concepto', async ({ page, request }) => {
    const e = await prepararObra(request, 'PGM');
    const actividades = await llamarApi<{ id: string; concepto_clave: string }[]>(request, 'control', 'GET', `/obras/${e.obraId}/actividades`);
    const elegida = actividades[0]!;
    await abrir(page, 'control', e);
    const expandir = page.getByRole('button', { name: 'Expandir todo el árbol' });
    if (await expandir.isVisible()) await expandir.click();
    await page.getByTestId('fila-del-concepto').filter({ hasText: elegida.concepto_clave }).locator('.arbol__activar').click();
    await trazarLineaSimple(page);
    await expect.poll(async () => (await trazosDe(request, e.planoId)).features.length).toBe(1);
    const enlaces = (await trazosDe(request, e.planoId)).features[0]!.properties.enlaces;
    expect(enlaces.some((x) => x.vigente && x.nodo_id === elegida.id)).toBe(true);
  });

  test('sin concepto, crear uno es una solicitud a Control: se mide con la clave provisional y al autorizar se queda', async ({ page, request }) => {
    const e = await prepararObra(request, 'PGS');
    const clave = `NVO-${e.sufijo}`;
    await abrir(page, 'residente', e);
    await trazarLineaSimple(page);
    const alta = page.getByRole('dialog', { name: 'Guardar línea' });
    await expect(alta.getByTestId('aviso-sin-concepto')).toBeVisible();
    await alta.getByRole('button', { name: 'Crear concepto' }).click();
    const forma = page.getByRole('form', { name: 'Solicitud de concepto' });
    await forma.getByLabel('Clave propuesta').fill(clave);
    await forma.getByLabel('Descripción').fill(`Concepto pedido ${e.sufijo}`);
    await forma.getByLabel('Unidad').selectOption({ index: 1 });
    await forma.getByRole('button', { name: 'Enviar solicitud a Control de obra' }).click();
    await expect(forma).toBeHidden();
    await expect(alta.getByLabel('Actividad 1')).not.toHaveValue('');
    await alta.getByRole('button', { name: 'Guardar trazo' }).click();
    await expect(page.getByRole('status').first()).toBeVisible();

    // No entró al catálogo: está pendiente en la bandeja de Control, y la partida lo dice.
    const buscado = await llamarApi<{ clave: string }[]>(request, 'control', 'GET', `/cuantificador/catalogo-de-conceptos?q=${clave}`);
    expect(buscado.filter((c) => c.clave === clave)).toHaveLength(0);
    const bandeja = await llamarApi<{ id: string; concepto_clave: string }[]>(request, 'control', 'GET', '/propuestas-de-estructura/bandeja');
    const pendiente = bandeja.find((p) => p.concepto_clave === clave.toUpperCase());
    expect(pendiente, 'la solicitud está en la bandeja de Control').toBeDefined();
    const antes = await llamarApi<{ id: string; concepto_clave: string; solicitud_de_concepto_estado: string | null }[]>(request, 'control', 'GET', `/obras/${e.obraId}/actividades`);
    const partida = antes.find((a) => a.concepto_clave === clave.toUpperCase())!;
    expect(partida.solicitud_de_concepto_estado).toBe('pendiente');
    // El aviso de la pantalla no prueba que el trazo ya esté guardado: se espera a que el servidor lo tenga.
    await expect.poll(async () => (await trazosDe(request, e.planoId)).features.length).toBeGreaterThan(0);
    const enlaces = (await trazosDe(request, e.planoId)).features[0]!.properties.enlaces;
    expect(enlaces.some((x) => x.vigente && x.nodo_id === partida.id)).toBe(true);

    // Control autoriza: la partida es la misma, con la clave definitiva del catálogo.
    await llamarApi(request, 'control', 'POST', `/propuestas-de-estructura/${pendiente!.id}/autorizar`, { prefijo: 'EST' });
    const despues = await llamarApi<{ id: string; concepto_clave: string; solicitud_de_concepto_estado: string | null }[]>(request, 'control', 'GET', `/obras/${e.obraId}/actividades`);
    const igual = despues.find((a) => a.id === partida.id)!;
    expect(igual.solicitud_de_concepto_estado).toBe('autorizada');
    expect(igual.concepto_clave).not.toBe(clave.toUpperCase());
  });

  test('sin concepto, elegir uno existente busca en el catálogo completo', async ({ page, request }) => {
    const e = await prepararObra(request, 'PGC');
    const enObra = await llamarApi<{ concepto_clave: string }[]>(request, 'control', 'GET', `/obras/${e.obraId}/actividades`);
    const catalogo = await llamarApi<{ clave: string; descripcion: string; actividad_id: string | null }[]>(
      request,
      'control',
      'GET',
      `/cuantificador/catalogo-de-conceptos?obra_id=${e.obraId}&limite=100`,
    );
    const ajeno = catalogo.find((c) => !c.actividad_id && !enObra.some((a) => a.concepto_clave === c.clave));
    expect(ajeno, 'el catálogo tiene conceptos que la obra aún no tiene').toBeDefined();
    await abrir(page, 'costos', e);
    await trazarLineaSimple(page);
    const alta = page.getByRole('dialog', { name: 'Guardar línea' });
    await alta.getByRole('button', { name: 'Elegir uno existente del catálogo' }).click();
    const guia = page.getByRole('dialog', { name: 'Elegir concepto' });
    await guia.getByLabel('Buscar concepto en el catálogo').fill(ajeno!.clave);
    await guia.getByRole('button', { name: new RegExp(ajeno!.clave) }).first().click();
    await expect(guia).toBeHidden();
    await expect(alta.getByLabel('Actividad 1')).not.toHaveValue('');
    await alta.getByRole('button', { name: 'Guardar trazo' }).click();
    await expect.poll(async () => (await trazosDe(request, e.planoId)).features.length).toBe(1);
    const despues = await llamarApi<{ id: string; concepto_clave: string }[]>(request, 'control', 'GET', `/obras/${e.obraId}/actividades`);
    expect(despues.some((a) => a.concepto_clave === ajeno!.clave)).toBe(true);
  });

  for (const ancho of [1280, 1024]) {
    test(`el panel derecho lista artefactos y «Trazando con» queda visible a ${ancho} px`, async ({ page, request }) => {
      const e = await prepararObra(request, 'PGA');
      const nombre = `Muro guía ${e.sufijo}`;
      await crearArtefactoAutorizado(request, {
        nombre,
        tipo: 'con_cadena',
        material: 'tabique_rojo',
        ubicacion: 'interior',
        altura_m: '2.8',
        partes: [{ nombre: 'Cuerpo', desde_m: '0', hasta_m: '2.8', rol: 'cuerpo' }],
        elementos: [],
      });
      await abrir(page, 'control', e, ancho);
      const listado = page.getByTestId('listado-de-artefactos');
      await expect(listado).toBeVisible();
      for (const columna of ['Clave', 'Descripción', 'Unidad', 'Familia']) await expect(listado.getByRole('columnheader', { name: columna })).toBeVisible();
      const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
      await barra.getByRole('button', { name: 'Línea', exact: true }).click();
      await page.getByRole('button', { name: '0.15 m' }).click();
      await listado.getByRole('button', { name: new RegExp(`Trazar con el artefacto ${nombre}`) }).click();
      const rotulo = page.getByTestId('rotulo-de-artefacto');
      await expect(rotulo).toContainText(`Trazando con: ${nombre}`);
      await page.screenshot({ path: `test-results/presupuesto-guia-${ancho}.png` });
      // El panel de opciones no tapa el rótulo: sus cajas no se cruzan y el rótulo cabe entero en la ventana.
      const r = (await rotulo.boundingBox())!;
      const opciones = await page.locator('.estacion__paneles').boundingBox();
      expect(r.x + r.width).toBeLessThanOrEqual(ancho);
      if (opciones) {
        const cruzan = r.x < opciones.x + opciones.width && r.x + r.width > opciones.x && r.y < opciones.y + opciones.height && r.y + r.height > opciones.y;
        expect(cruzan, 'el panel de opciones cubre «Trazando con»').toBe(false);
      }
    });
  }
});
