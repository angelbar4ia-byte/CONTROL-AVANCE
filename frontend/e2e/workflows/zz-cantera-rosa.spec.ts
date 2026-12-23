import { altoPropio, cajaEstable, entrarComo, expect, llamarApi, pulsarMarca, test, ponerClaveAlArtefacto } from '../infraestructura';

/**
 * Muro de cantera rosa de 20 cm, EJ-840 (decisión del usuario 2026-11-22: sillar y cantera rosa primero como ELEMENTO; el artefacto después).
 *
 *  1. La biblioteca trae Muros › Muros de cantera rosa con EJ-840, junto al sillar amarillo y el tabique.
 *  2. La tarjeta calcula con la pieza PET-00014 45×25×20 (8.27 pza y 0.0238 m³ por m² con 2 cm de junta y 5 %), con el concepto NUEVO PROPUESTO EJ-840
 *     (clave provisional, sin destajo ni precio) y sin conciliación: no se asume que EST-02080 sea la cantera rosa.
 *  3. F6: el desperdicio sale del driver `desperdicio_mamposteria` de la obra y lo tecleado manda.
 *  4. Costos propone el concepto nuevo y no autoriza; Control de obra lo autoriza y nace la versión (idempotente en una base ya usada).
 *  5. Una plantilla de muro con material cantera rosa ya no bloquea como «material sin concepto»: toma EJ-840 como mampostería implícita, se valida
 *     con casilla y un trazo la elige. Rango de castillos reservado: 18.0.
 */

test.describe('Cuantificador · muro de cantera rosa EJ-840', () => {
  test.setTimeout(180_000);

  test('la tarjeta calcula, no concilia, lee el driver y Costos propone el concepto nuevo que Control autoriza', async ({ page, browser, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `CAN-${sufijo}`,
    });
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, {
      nombre: 'Muro de cantera',
      archivo_url: 'planos/muro-de-cantera.dwg',
    });
    const url = `/cuantificador?obra=${obra.id}&plano=${plano.id}`;
    await page.setViewportSize({ width: 1400, height: 1100 });
    await entrarComo(page, 'control');
    await page.goto(url);
    const pestanas = page.getByRole('tablist', { name: 'Panel lateral' });
    await pestanas.getByRole('tab', { name: /^Elementos/ }).click();
    const biblioteca = page.getByRole('tabpanel', { name: /Elementos/ }).getByRole('navigation', { name: 'Biblioteca de elementos' });
    await biblioteca.getByRole('button', { name: 'Expandir todo' }).click();
    const area = page.getByRole('region', { name: 'Elementos', exact: true });

    // --- 1. La biblioteca ---------------------------------------------------------------------------------------------
    await expect(biblioteca.getByRole('button', { name: /Muros de cantera rosa/ })).toBeVisible();
    await expect(biblioteca.getByRole('button', { name: /Muros de sillar/ })).toBeVisible();
    await expect(biblioteca.getByRole('button', { name: /^EJ-840\b/ })).toBeVisible();
    await expect(biblioteca.getByRole('button', { name: /^BAP-01010\b/ })).toBeVisible();

    // --- 2. La tarjeta: pieza real, concepto propuesto, sin conciliación ------------------------------------------------------
    await biblioteca.getByRole('button', { name: /^EJ-840\b/ }).click();
    const muro = area.getByRole('article', { name: /EJ-840/ });
    await expect(muro.getByTestId('sillar-piezas')).toContainText('8.27 pza');
    await expect(muro.getByTestId('sillar-mezcla')).toContainText('0.0238 m³');
    await expect(muro.getByTestId('sillar-espesor')).toContainText('20.0 cm');
    await expect(muro.getByTestId('sillar-mano-de-obra')).toContainText('Sin destajo');
    await expect(muro.getByTestId('sillar-concepto')).toContainText('EJ-840 · propuesto');
    await expect(muro.getByRole('region', { name: 'Concepto que lo paga' })).toContainText('Concepto propuesto');
    await expect(muro.getByTestId('sillar-sin-conciliacion')).toBeVisible();
    await expect(muro.getByRole('region', { name: 'Pendientes por confirmar' })).toContainText('gris');
    await muro.getByLabel('Cantidad', { exact: true }).fill('100');
    await expect(muro.getByTestId('sillar-total')).toContainText('827.4 pza (828 a comprar)');

    // --- 3. F6: el desperdicio sale del driver de la obra y lo tecleado manda ------------------------------------------------
    const usado = muro.locator('[data-driver-usado="desperdicio_mamposteria"]');
    await expect(usado).toHaveAttribute('data-fuente', 'defecto');
    await llamarApi(request, 'control', 'PUT', `/obras/${obra.id}/drivers/desperdicio_mamposteria`, { valor: '10' });
    await page.reload();
    await pestanas.getByRole('tab', { name: /^Elementos/ }).click();
    await biblioteca.getByRole('button', { name: 'Expandir todo' }).click();
    await biblioteca.getByRole('button', { name: /^EJ-840\b/ }).click();
    await expect(usado).toHaveAttribute('data-fuente', 'obra');
    await expect(muro.getByTestId('sillar-piezas')).toContainText('8.67 pza');
    await muro.getByLabel('Desperdicio de mampostería').fill('5');
    await expect(muro.getByTestId('sillar-piezas')).toContainText('8.27 pza');
    await expect(usado).toHaveAttribute('data-fuente', 'peticion');

    // --- 4. Costos propone el concepto nuevo, Control de obra lo autoriza ----------------------------------------------------------
    // El concepto EJ-840 es de toda la organización: en una base ya usada ya hay uno vigente y proponer es idempotente; en una base limpia (CI)
    // se recorre el ciclo completo.
    const previas = await llamarApi<{ estado: string }[]>(request, 'control', 'GET', '/biblioteca-de-elementos/sillar/EJ-840/propuestas');
    const yaHayVigente = previas.some((p) => p.estado !== 'rechazada');
    const costos = await browser.newPage();
    await entrarComo(costos, 'costos');
    await costos.goto(url);
    await costos.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Elementos/ }).click();
    const bibCostos = costos.getByRole('tabpanel', { name: /Elementos/ }).getByRole('navigation', { name: 'Biblioteca de elementos' });
    await bibCostos.getByRole('button', { name: 'Expandir todo' }).click();
    await bibCostos.getByRole('button', { name: /^EJ-840\b/ }).click();
    const canteraCostos = costos.getByRole('region', { name: 'Elementos', exact: true }).getByRole('article', { name: /EJ-840/ });
    await expect(canteraCostos.getByRole('button', { name: 'Autorizar' })).toHaveCount(0);
    await expect(canteraCostos.getByRole('button', { name: /Confirmar cálculo/ })).toHaveCount(0); // sin composición del catálogo no hay versión que proponer
    await canteraCostos.getByRole('button', { name: /Proponer el concepto nuevo EJ-840/ }).click();
    if (yaHayVigente) {
      await expect(canteraCostos.getByTestId('sillar-aviso')).toContainText('ya hay uno vigente');
    } else {
      await expect(canteraCostos.getByTestId('sillar-aviso')).toContainText('espera la autorización de Control de obra');
      await expect(canteraCostos.locator('[data-propuesta="EJ-840"]')).toContainText('Pendiente');
    }
    await costos.close();

    await page.reload();
    await pestanas.getByRole('tab', { name: /^Elementos/ }).click();
    await biblioteca.getByRole('button', { name: 'Expandir todo' }).click();
    await biblioteca.getByRole('button', { name: /^EJ-840\b/ }).click();
    const propuesta = muro.locator('[data-propuesta="EJ-840"]').first();
    if (!yaHayVigente) {
      await propuesta.getByRole('button', { name: 'Autorizar' }).click();
    }
    await expect(propuesta).toContainText(/Autorizada · versión \d+/);
    await expect(propuesta).toContainText('Concepto nuevo');
  });

  test('una plantilla de cantera rosa ya no bloquea «sin concepto»: toma EJ-840, se valida y un trazo la elige', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const castillo = `KC${sufijo}`;
    // El alto propio hace única la firma del castillo (la biblioteca rechaza un segundo castillo idéntico).
    await llamarApi(request, 'control', 'POST', '/elementos-parametricos', {
      clave: castillo, nombre: `Castillo ${castillo}`, tipo: 'castillo', parametros: { alto: Number(altoPropio(18).toFixed(5)) },
    });
    const elementos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/elementos-parametricos');
    await llamarApi(request, 'control', 'POST', `/elementos-parametricos/${elementos.find((e) => e.clave === castillo)!.id}/conceptos-por-contexto`, {
      clave_propuesta: `EJC${sufijo}`.slice(0, 20), descripcion: `Concepto de ${castillo}`, unidad: 'pza', toma: { concreto: true, acero: true, cimbra: true },
    });
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `CAP-${sufijo}`,
    });
    const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, {
      nombre: 'Barda de cantera',
      archivo_url: 'planos/barda-de-cantera.dwg',
    });
    const muro = (
      await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, {
        version_plano: 1, fuente: 'pdf', geometria_wkt: 'LINESTRING(0 0, 10 0)', grosor_m: '0.20', alineacion: 'centro',
        enlaces: [{ medida: 'longitud', factor: '1', actividad_id: actividad!.id }],
      })
    ).trazo_id;
    const nombre = `Barda de cantera ${sufijo}`;
    // Nace por validar: lo valida la pantalla y Control de obra le pone su clave definitiva (lo que lo autoriza a trazarse).
    const plantilla = await llamarApi<{ id: string }>(request, 'control', 'POST', '/muro-plantillas', {
      nombre, tipo: 'confinado', material: 'cantera_rosa', ubicacion: 'barda', altura_m: '2.6', elementos: [{ ref: castillo }],
    });

    await page.setViewportSize({ width: 1400, height: 1100 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad!.id}`);
    const pestanas = page.getByRole('tablist', { name: 'Panel lateral' });
    await pestanas.getByRole('tab', { name: /^Artefacto/ }).click();
    await page.getByRole('navigation', { name: 'Plantillas de muro' }).getByRole('button', { name: new RegExp(nombre) }).click();
    const area = page.getByRole('region', { name: 'Artefacto', exact: true });
    await expect(area.getByLabel('Nombre de la plantilla')).toHaveValue(nombre);
    await expect(area.getByLabel('Material de la plantilla')).toHaveValue('cantera_rosa');

    // --- Ya no bloquea: EJ-840 es la mampostería implícita (concepto propuesto) y se revisa como cualquier elemento ------------
    const validacion = area.getByRole('group', { name: 'Validación contra la matriz' });
    await expect(validacion.getByRole('list', { name: 'Alertas de la plantilla' })).toBeVisible();
    await expect(validacion.locator('[data-codigo="material_sin_elemento"]')).toHaveCount(0);
    await expect(validacion.locator('[data-codigo="material_sin_concepto"]')).toHaveCount(0);
    await expect(validacion.locator('[data-codigo="sin_concepto"]')).toHaveCount(0);
    await expect(validacion.locator('li[data-nivel="bloquea"]')).toHaveCount(0);
    await expect(validacion.getByText(/EJ-840/).first()).toBeVisible(); // la mampostería de la cantera es un elemento más de la revisión
    const validar = validacion.getByRole('button', { name: 'Validar la plantilla' });
    await validacion.getByLabel('Acepto las alertas por revisar').check();
    await validar.click();
    await expect(area.getByText('Plantilla validada.')).toBeVisible();
    await ponerClaveAlArtefacto(request, plantilla.id, `E2E-CR-${sufijo}`);

    // --- El selector de elementos de muro ofrece EJ-840 ----------------------------------------------------------------------------
    const opciones = await area.getByLabel('Agregar un elemento a la plantilla').locator('option').allTextContents();
    expect(opciones.some((o) => /^EJ-840/.test(o))).toBe(true);

    // --- Un trazo elige la plantilla de cantera ------------------------------------------------------------------------------------------
    await pestanas.getByRole('tab', { name: /^Trazos/ }).click();
    const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
    await barra.getByRole('button', { name: 'Seleccionar', exact: true }).click();
    const lienzo = page.getByRole('img', { name: 'Plano con sus trazos' });
    await cajaEstable(page, lienzo);
    await pulsarMarca(page, page.locator('.visor__trazo').first());
    await page.getByRole('group', { name: 'Tipo de muro' }).last().getByRole('button', { name: 'Confinado' }).click();
    await page.getByLabel('Plantilla de muro', { exact: true }).selectOption(plantilla.id);
    const clasificacion = async () =>
      llamarApi<{ tipo: string; material: string; ubicacion: string; plantilla_id: string | null }>(request, 'control', 'GET', `/trazos/${muro}/muro/clasificacion`);
    await expect.poll(async () => (await clasificacion()).plantilla_id).toBe(plantilla.id);
    expect(await clasificacion()).toMatchObject({ tipo: 'confinado', material: 'cantera_rosa', ubicacion: 'barda' });
  });
});
