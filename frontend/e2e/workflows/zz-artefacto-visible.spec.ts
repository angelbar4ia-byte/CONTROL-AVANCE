import { altoPropio, cajaEstable, entrarComo, expect, llamarApi, pulsarMarca, test } from '../infraestructura';

/**
 * Artefacto visible (D-659 §2): el artefacto se ve donde se usa.
 *  1. Al trazar un muro, el pie de la paleta Construir dice con qué artefacto se traza («Muro confinado tipo X · v1 · por validar …»);
 *     sin plantilla lo dice en ámbar y avisa que no sumará castillos ni cadenas.
 *  2. La pestaña «Artefacto» tiene tres zonas (lista · área de trabajo · parámetros) y el centro muestra las cantidades de lo que interviene,
 *     que se recalculan al cambiar un parámetro.
 *  3. El detalle del trazo nombra su artefacto y el presupuesto marca el concepto que ese artefacto alimenta.
 */

test.describe('Cuantificador · artefacto visible', () => {
  test.setTimeout(150_000);

  test('el rótulo, las tres zonas, el trazo y el presupuesto dicen el artefacto', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `ARV-${sufijo}`,
    });
    const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, {
      nombre: 'Artefacto visible',
      archivo_url: 'planos/artefacto-visible.dwg',
    });
    const clave = `V${sufijo}`;
    await llamarApi(request, 'control', 'POST', '/elementos-parametricos', {
      clave,
      nombre: `Castillo ${clave}`,
      tipo: 'castillo',
      parametros: { alto: Number(altoPropio(31).toFixed(5)) },
    });
    const nombre = `Muro confinado tipo ${sufijo}`;
    await llamarApi(request, 'control', 'POST', '/muro-plantillas', {
      nombre,
      tipo: 'con_cadena',
      material: 'tabique_rojo',
      ubicacion: 'interior',
      altura_m: '2.8',
      partes: [{ nombre: 'Cuerpo', desde_m: '0', hasta_m: '2.8', rol: 'cuerpo' }],
      elementos: [{ ref: clave }],
    });
    const completo = `${nombre} · v1 · por validar`;

    await page.setViewportSize({ width: 1280, height: 900 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad!.id}`);
    const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
    const lienzo = page.getByRole('img', { name: 'Plano con sus trazos' });
    const c = await cajaEstable(page, lienzo);

    // 1. Sin plantilla: ámbar y con aviso.
    await barra.getByRole('button', { name: 'Línea', exact: true }).click();
    await page.getByRole('button', { name: '0.15 m' }).click();
    await page.getByRole('group', { name: 'Tipo de muro' }).getByRole('button', { name: 'Con cadena' }).click();
    const rotulo = page.getByTestId('rotulo-de-artefacto');
    await expect(rotulo).toHaveAttribute('data-con-plantilla', 'no');
    await expect(rotulo).toContainText('Trazando con: Sin plantilla');
    await expect(page.getByTestId('aviso-sin-plantilla')).toContainText('no suma castillos ni cadenas');

    // Con plantilla: el nombre completo, aunque el panel de opciones esté plegado (el rótulo vive en el pie de la paleta).
    await page.getByLabel('Plantilla del muro nuevo').selectOption({ label: `${nombre} · v1 (por validar)` });
    await expect(rotulo).toHaveAttribute('data-con-plantilla', 'si');
    await expect(rotulo).toContainText(`Trazando con: ${completo}`);
    await page.mouse.click(c.x + c.width * 0.55, c.y + c.height * 0.6);
    await page.mouse.click(c.x + c.width * 0.9, c.y + c.height * 0.6);
    await expect.poll(async () => (await llamarApi<{ features: unknown[] }>(request, 'control', 'GET', `/planos/${plano.id}/trazos`)).features.length).toBe(1);

    // 3a. El detalle del trazo nombra el artefacto y lo que lo compone.
    await barra.getByRole('button', { name: 'Seleccionar', exact: true }).click();
    await pulsarMarca(page, page.locator('.visor__trazo').first());
    await expect(page.getByTestId('nombre-del-artefacto-del-trazo')).toHaveText(completo);
    await expect(page.getByRole('region', { name: 'Elementos de la plantilla' }).locator(`[data-elemento="${clave}"]`)).toBeVisible();
    await expect(page.getByTestId('esto-no-cuenta')).toContainText(clave); // ningún concepto lo paga aún: el motivo se ve en el trazo

    // 3b. El presupuesto marca, discreto, qué concepto alimenta el artefacto; el renglón del concepto en foco lo nombra.
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Presupuesto/ }).click();
    await expect(page.getByTestId('insignia-de-artefacto').first()).toHaveAttribute('aria-label', new RegExp(`Artefacto: ${nombre}`));
    await expect(page.getByTestId('renglon-foco').getByTestId('artefactos-del-concepto')).toContainText(nombre);

    // 2. La pestaña Artefacto: lista · centro · parámetros. Abrirla desde el rótulo (un clic) deja la plantilla elegida.
    await barra.getByRole('button', { name: 'Línea', exact: true }).click();
    await page.getByTestId('rotulo-de-artefacto').getByRole('button').click();
    const area = page.getByRole('region', { name: 'Artefacto', exact: true });
    await expect(area.getByTestId('nombre-del-artefacto')).toHaveText(completo);
    await expect(page.getByRole('navigation', { name: 'Plantillas de muro' })).toBeVisible(); // la lista
    const centro = area.getByRole('region', { name: 'Área de trabajo del artefacto' });
    const parametros = area.getByRole('complementary', { name: 'Parámetros del artefacto' });
    await expect(centro).toBeVisible();
    await expect(parametros).toBeVisible();
    const cc = (await centro.boundingBox())!;
    const cp = (await parametros.boundingBox())!;
    expect(cp.x).toBeGreaterThan(cc.x + cc.width - 2); // los parámetros quedan a la derecha del centro
    const fila = centro.locator(`[data-elemento="${clave}"]`);
    await expect(fila).toContainText('Sin concepto para este contexto');
    await expect(fila).toContainText('2 pza × 2.8 m = 5.6 ml'); // 6 m de muestra: dos castillos de extremo a 2.80 m
    await expect(centro.locator('[data-fila="mamposteria"]')).toContainText('16.8 m²');

    // Las cantidades se recalculan al cambiar un parámetro de la columna derecha.
    await parametros.getByLabel('Altura de la plantilla (m)').fill('3');
    await expect(fila).toContainText('2 pza × 3 m = 6 ml');
    await expect(centro.locator('[data-fila="mamposteria"]')).toContainText('18 m²');
    await parametros.getByLabel('Largo del muro de muestra (m)').fill('10');
    await expect(centro.locator('[data-fila="mamposteria"]')).toContainText('30 m²');
  });
});
