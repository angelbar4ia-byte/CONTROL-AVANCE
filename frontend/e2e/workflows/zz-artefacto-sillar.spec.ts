import { altoPropio, cajaEstable, entrarComo, expect, llamarApi, pulsarMarca, test, crearArtefactoAutorizado, ponerClaveAlArtefacto } from '../infraestructura';

/**
 * Artefacto del muro de sillar y de cantera rosa (decisión del usuario 2026-11-22: «primero como elemento y después realizamos el artefacto; los
 * paramétricos utilizan los artefactos para los drivers»).
 *
 *  1. Pestaña Artefacto: una plantilla de cantera rosa muestra la mampostería del artefacto (espesor 20 cm, mortero MEZ-07010, 8.27 pza y 0.0238 m³ por m²:
 *     los mismos números del elemento) con la junta de siempre; la junta propia del artefacto la cambia, se guarda y sobrevive a recargar.
 *  2. El desperdicio no se guarda en el artefacto: lo lee del driver `desperdicio_mamposteria` de la obra (fuente «obra»).
 *  3. Regresión por API: el artefacto da exactamente lo del elemento (sillar y cantera) con los defectos actuales.
 *  4. Block hueco sigue bloqueando (sin concepto): el bloque lo dice y la plantilla no se valida.
 *  5. Una plantilla confinada de cantera con castillo y junta propia se valida con casilla y un trazo la elige. Rango de castillos reservado: 21.0.
 */

test.describe('Cuantificador · artefacto del muro de sillar y cantera rosa', () => {
  test.setTimeout(180_000);

  test('la mampostería del artefacto, su junta propia y el driver del desperdicio', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `ASI-${sufijo}`,
    });
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, {
      nombre: 'Artefacto de sillar',
      archivo_url: 'planos/artefacto-de-sillar.dwg',
    });
    const nombre = `Barda de cantera ${sufijo}`;
    await crearArtefactoAutorizado(request, {
      nombre, tipo: 'tabique', material: 'cantera_rosa', ubicacion: 'barda', altura_m: '2.6', elementos: [{ ref: 'EJ-840' }],
    });

    await page.setViewportSize({ width: 1400, height: 1100 });
    await entrarComo(page, 'control');
    const abrir = async () => {
      await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
      await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Artefacto/ }).click();
      await page.getByRole('navigation', { name: 'Plantillas de muro' }).getByRole('button', { name: new RegExp(nombre) }).click();
      return page.getByRole('region', { name: 'Artefacto', exact: true });
    };
    let area = await abrir();
    let bloque = area.getByTestId('mamposteria-del-artefacto');

    // --- 1. Los números del elemento, con la junta de siempre ------------------------------------------------------------------
    await expect(bloque.getByTestId('mamposteria-elemento')).toContainText('EJ-840');
    await expect(bloque.getByTestId('mamposteria-espesor')).toContainText('20.0 cm');
    await expect(bloque.getByTestId('mamposteria-mortero')).toContainText('MEZ-07010');
    await expect(bloque.getByTestId('mamposteria-junta')).toHaveAttribute('data-fuente', 'defecto');
    await expect(bloque.getByTestId('mamposteria-piezas')).toContainText('8.27 pza');
    await expect(bloque.getByTestId('mamposteria-mezcla')).toContainText('0.0238 m³');

    // --- La junta propia del artefacto: cambia el cálculo, se guarda y sobrevive a recargar --------------------------------------
    await area.getByLabel('Junta de EJ-840 (cm)').fill('1');
    await expect(bloque.getByTestId('mamposteria-junta')).toHaveAttribute('data-fuente', 'artefacto');
    await expect(bloque.getByTestId('mamposteria-piezas')).toContainText('8.78 pza');
    await expect(bloque.getByTestId('mamposteria-mezcla')).toContainText('0.0125 m³');
    await area.getByRole('button', { name: 'Guardar cambios' }).click();
    // Un artefacto autorizado no se edita en su lugar: el cambio nace como versión 2, por validar.
    await expect(area.getByText(/Nació la versión 2/)).toBeVisible();
    area = await abrir();
    bloque = area.getByTestId('mamposteria-del-artefacto');
    await expect(area.getByLabel('Junta de EJ-840 (cm)')).toHaveValue('1');
    await expect(bloque.getByTestId('mamposteria-piezas')).toContainText('8.78 pza');

    // --- 2. El desperdicio lo lee del driver de la obra: 5 % de partida, luego 10 % -------------------------------------------------
    const usado = bloque.locator('[data-driver-usado="desperdicio_mamposteria"]');
    await expect(usado).toHaveAttribute('data-fuente', 'defecto');
    await llamarApi(request, 'control', 'PUT', `/obras/${obra.id}/drivers/desperdicio_mamposteria`, { valor: '10' });
    area = await abrir();
    bloque = area.getByTestId('mamposteria-del-artefacto');
    await expect(bloque.locator('[data-driver-usado="desperdicio_mamposteria"]')).toHaveAttribute('data-fuente', 'obra');
    await expect(bloque.getByTestId('mamposteria-piezas')).toContainText('9.20 pza');
    await expect(bloque.getByTestId('mamposteria-mezcla')).toContainText('0.0131 m³');
  });

  test('regresión: el artefacto da exactamente lo del elemento con los defectos actuales y block hueco bloquea', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    // --- 3. Por API, diferencia cero -------------------------------------------------------------------------------------------------
    for (const [material, clave] of [['sillar_amarillo', 'BAP-01010'], ['cantera_rosa', 'EJ-840']] as const) {
      for (const cantidad of [1, 100, 1234.5]) {
        const elemento = await llamarApi<Record<string, unknown>>(request, 'control', 'POST', `/biblioteca-de-elementos/sillar/${clave}/calcular`, { cantidad });
        const artefacto = await llamarApi<Record<string, unknown>>(request, 'control', 'POST', '/muro-artefacto/mamposteria/calcular', { material, cantidad });
        const { artefacto: parametros, ...resto } = artefacto;
        expect(resto).toEqual(elemento);
        expect(parametros).toMatchObject({ elemento: clave, mortero: 'MEZ-07010', junta_cm: 2, junta_fuente: 'defecto' });
      }
    }

    // --- 4. Block hueco: sin concepto, bloquea ------------------------------------------------------------------------------------------
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `ASB-${sufijo}`,
    });
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Block hueco', archivo_url: 'planos/block.dwg' });
    const nombre = `Barda de block ${sufijo}`;
    // Este no se traza (block hueco no tiene concepto y no se puede validar): se crea sin autorizar, a propósito.
    await llamarApi(request, 'control', 'POST', '/muro-plantillas', { nombre, tipo: 'tabique', material: 'block_hueco', ubicacion: 'barda', altura_m: '2.6', elementos: [] });
    await page.setViewportSize({ width: 1400, height: 1100 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Artefacto/ }).click();
    await page.getByRole('navigation', { name: 'Plantillas de muro' }).getByRole('button', { name: new RegExp(nombre) }).click();
    const area = page.getByRole('region', { name: 'Artefacto', exact: true });
    await expect(area.getByTestId('mamposteria-bloquea')).toContainText('no tiene concepto');
    const validacion = area.getByRole('group', { name: 'Validación contra la matriz' });
    await expect(validacion.locator('[data-codigo="material_sin_concepto"]')).toHaveCount(1);
    await expect(validacion.locator('li[data-nivel="bloquea"]')).not.toHaveCount(0);
  });

  test('una plantilla confinada de cantera con castillo y junta propia se valida con casilla y un trazo la elige', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const castillo = `KS${sufijo}`;
    await llamarApi(request, 'control', 'POST', '/elementos-parametricos', {
      clave: castillo, nombre: `Castillo ${castillo}`, tipo: 'castillo', parametros: { alto: Number(altoPropio(21).toFixed(5)) },
    });
    const elementos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/elementos-parametricos');
    await llamarApi(request, 'control', 'POST', `/elementos-parametricos/${elementos.find((e) => e.clave === castillo)!.id}/conceptos-por-contexto`, {
      clave_propuesta: `EJS${sufijo}`.slice(0, 20), descripcion: `Concepto de ${castillo}`, unidad: 'pza', toma: { concreto: true, acero: true, cimbra: true },
    });
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `ASC-${sufijo}`,
    });
    const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Barda', archivo_url: 'planos/barda-as.dwg' });
    const muro = (
      await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, {
        version_plano: 1, fuente: 'pdf', geometria_wkt: 'LINESTRING(0 0, 10 0)', grosor_m: '0.20', alineacion: 'centro',
        enlaces: [{ medida: 'longitud', factor: '1', actividad_id: actividad!.id }],
      })
    ).trazo_id;
    const nombre = `Barda de cantera con castillo ${sufijo}`;
    // Nace por validar: lo valida la pantalla (casilla y botón), y Control de obra le pone su clave definitiva, que es lo que lo autoriza a trazarse.
    const plantilla = await llamarApi<{ id: string; elementos: { ref: string; junta_cm: string | null }[] }>(request, 'control', 'POST', '/muro-plantillas', {
      nombre, tipo: 'confinado', material: 'cantera_rosa', ubicacion: 'barda', altura_m: '2.6',
      elementos: [{ ref: castillo }, { ref: 'EJ-840', junta_cm: '1.5' }],
    });
    expect(plantilla.elementos.find((e) => e.ref === 'EJ-840')!.junta_cm).toBe('1.5');

    await page.setViewportSize({ width: 1400, height: 1100 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad!.id}`);
    const pestanas = page.getByRole('tablist', { name: 'Panel lateral' });
    await pestanas.getByRole('tab', { name: /^Artefacto/ }).click();
    await page.getByRole('navigation', { name: 'Plantillas de muro' }).getByRole('button', { name: new RegExp(nombre) }).click();
    const area = page.getByRole('region', { name: 'Artefacto', exact: true });
    await expect(area.getByTestId('mamposteria-junta')).toContainText('1.5 cm');
    await expect(area.getByTestId('mamposteria-junta')).toHaveAttribute('data-fuente', 'artefacto');
    const validacion = area.getByRole('group', { name: 'Validación contra la matriz' });
    await expect(validacion.locator('li[data-nivel="bloquea"]')).toHaveCount(0);
    await validacion.getByLabel('Acepto las alertas por revisar').check();
    await validacion.getByRole('button', { name: 'Validar la plantilla' }).click();
    await expect(area.getByText('Plantilla validada.')).toBeVisible();
    await ponerClaveAlArtefacto(request, plantilla.id, `E2E-SC-${sufijo}`);

    await pestanas.getByRole('tab', { name: /^Trazos/ }).click();
    const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
    await barra.getByRole('button', { name: 'Seleccionar', exact: true }).click();
    const lienzo = page.getByRole('img', { name: 'Plano con sus trazos' });
    await cajaEstable(page, lienzo);
    await pulsarMarca(page, page.locator('.visor__trazo').first());
    await page.getByRole('group', { name: 'Tipo de muro' }).last().getByRole('button', { name: 'Confinado' }).click();
    await page.getByLabel('Plantilla de muro', { exact: true }).selectOption(plantilla.id);
    const clasificacion = async () => llamarApi<{ material: string; plantilla_id: string | null }>(request, 'control', 'GET', `/trazos/${muro}/muro/clasificacion`);
    await expect.poll(async () => (await clasificacion()).plantilla_id).toBe(plantilla.id);
    expect(await clasificacion()).toMatchObject({ material: 'cantera_rosa' });
  });
});
