import { cajaEstable, entrarComo, expect, hayRoles, llamarApi, motivoSinRoles, test } from '../infraestructura';

/**
 * Altura por partes del muro en el panel de la herramienta Línea: nombre, desde, hasta, «suma», quitar y «+ Parte».
 * Además deja capturas del panel y de la pantalla en claro y en oscuro (E2E_CAPTURAS=carpeta) para revisarlas a ojo.
 */

const ROLES_ZV = ['control'] as const;

test.describe('Cuantificador · altura por partes', () => {
  test.skip(!hayRoles(...ROLES_ZV), motivoSinRoles(...ROLES_ZV));
  test.setTimeout(120_000);

  test('se agregan, editan y quitan partes, y el panel se ve bien en claro y en oscuro', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `ALT-${sufijo}`,
    });
    const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, {
      nombre: 'Alturas',
      archivo_url: 'planos/alturas.dwg',
    });

    await page.emulateMedia({ colorScheme: 'light' });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad!.id}`);
    const barra = page.getByRole('toolbar', { name: 'Herramientas de trazo' });
    // La app redirige dos veces al cargar y remonta el cuantificador: sin esperar a que el lienzo se asiente, el clic en «Línea» podía perderse.
    await cajaEstable(page, page.getByRole('img', { name: 'Plano con sus trazos' }));
    await barra.getByRole('button', { name: 'Línea', exact: true }).click();
    const cabeza = page.locator('.opciones__cabeza[aria-expanded="false"]');
    if ((await cabeza.count()) > 0) await cabeza.first().click();

    const panel = page.locator('.alturas');
    await expect(panel).toBeVisible();
    await expect(panel.getByText('Altura por partes')).toBeVisible();
    // El muro nace por el EJE (1 cara; el defecto de 2 caras duplicaba los m² de la mampostería): no se dice de qué lado queda el interior. Con 2 caras sí.
    await expect(page.getByRole('button', { name: 'Eje', exact: true })).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByRole('button', { name: 'Interior a la izquierda' })).toHaveCount(0);
    await page.getByRole('button', { name: '2 caras', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Interior a la izquierda' })).toBeVisible();
    await panel.getByRole('button', { name: 'Por partes' }).click();
    // Nace con las cuatro partes precargadas.
    await expect(panel.getByLabel('Nombre de la parte 4')).toHaveValue('Enrase');
    await expect(panel.getByLabel('Nombre de la parte 3')).toHaveValue('Cerramiento');
    await expect(panel.getByRole('checkbox')).toHaveCount(4);
    await expect(panel.getByRole('checkbox').nth(2)).not.toBeChecked(); // el cerramiento no suma

    await panel.getByLabel('Hasta (m) de la parte 4').fill('3.1');
    await panel.getByRole('button', { name: '+ Parte' }).click();
    await expect(panel.getByLabel('Desde (m) de la parte 5')).toHaveValue('3.1'); // la parte nueva sigue donde acaba la última
    await panel.getByLabel('Nombre de la parte 5').fill('Remate');

    const captura = async (nombre: string) => {
      const carpeta = process.env.E2E_CAPTURAS;
      if (!carpeta) return;
      await panel.screenshot({ path: `${carpeta}/${nombre}-panel.png` });
      await page.screenshot({ path: `${carpeta}/${nombre}-pantalla.png` });
    };
    await captura('claro');
    await page.getByRole('button', { name: /^Tema/ }).click(); // sistema → claro
    await page.getByRole('button', { name: /^Tema/ }).click(); // → oscuro
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'oscuro');
    await captura('oscuro');

    await panel.getByRole('button', { name: 'Quitar la parte 5' }).click();
    await expect(panel.getByLabel('Nombre de la parte 5')).toHaveCount(0);
    await expect(panel.getByLabel('Nombre de la parte 4')).toHaveValue('Enrase');
    await panel.getByRole('button', { name: 'Altura única' }).click();
    await expect(panel.getByLabel('Nombre de la parte 1')).toHaveCount(0);
    await expect(panel.getByRole('button', { name: '+ Parte' })).toHaveCount(0);
  });
});
