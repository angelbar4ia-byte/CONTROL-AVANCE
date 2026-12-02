import { crearPlanoSinEscala, entrarComo, expect, hayRoles, llamarApi, motivoSinRoles, test } from '../infraestructura';

/**
 * Escala automática (Fase 2): la hoja de un PDF dice «ESC. 1:50».
 *
 *  1. «Proponer la escala» lee el texto de la hoja y ofrece 1:50, con lo que cubriría la hoja.
 *  2. No se aplica sola: el plano sigue sin calibrar hasta confirmar.
 *  3. Al confirmar, el plano queda calibrado con la escala de un PDF a su tamaño de impresión.
 *  4. Un plano que no es PDF no ofrece la propuesta.
 */

const ROLES_ZB = ['control'] as const;

// Hoja de 300×200 puntos con el rótulo «ESC. 1:50» (Helvetica, sin fuente incrustada).
const PDF = [
  '%PDF-1.4',
  '1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj',
  '2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj',
  '3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Resources<</Font<</F1 5 0 R>>>>/Contents 4 0 R>>endobj',
  '4 0 obj<</Length 44>>stream',
  'BT /F1 12 Tf 20 20 Td (ESC. 1:50) Tj ET',
  'endstream endobj',
  '5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj',
  'trailer<</Root 1 0 R/Size 6>>',
  '%%EOF',
].join('\n');

test.describe('Cuantificador · escala automática', () => {
  test.skip(!hayRoles(...ROLES_ZB), motivoSinRoles(...ROLES_ZB));
  test.setTimeout(120_000);

  test('la escala que dice la hoja se propone y solo se aplica al confirmar', async ({ page, request }) => {
    const clave = `ESA-${Date.now().toString(36).toUpperCase()}`;
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
      clave,
    });
    // Un plano que nace SIN escala (como de verdad): la propuesta de la hoja es lo que lo calibra.
    const pdf = await crearPlanoSinEscala(request, obra.id, { nombre: 'Con escala', archivo_url: 'e2e/escala.pdf' });
    const dwg = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, {
      nombre: 'Sin PDF',
      archivo_url: 'e2e/sin-pdf.dwg',
    });
    await page.route('**/api/v1/planos/*/archivo', (ruta) =>
      ruta.fulfill({
        json: {
          url: 'http://127.0.0.1:5173/__e2e/escala.pdf',
          expira_en_segundos: 900,
          expira_en: new Date(Date.now() + 900_000).toISOString(),
        },
      }),
    );
    await page.route('**/__e2e/escala.pdf', (ruta) => ruta.fulfill({ contentType: 'application/pdf', body: PDF }));
    const escala = async () =>
      (await llamarApi<{ id: string; escala_m_por_unidad: string | null }[]>(request, 'control', 'GET', `/obras/${obra.id}/planos`)).find(
        (p) => p.id === pdf.id,
      )?.escala_m_por_unidad ?? null;

    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${pdf.id}`);
    const funciones = page.getByRole('toolbar', { name: 'Funciones' });

    // --- 1. Se propone lo que dice la hoja -----------------------------------------------------------------
    await funciones.getByRole('button', { name: 'Proponer la escala' }).click();
    const hoja = page.getByRole('dialog', { name: 'Proponer la escala' });
    await expect(hoja.getByRole('radio', { name: /1:50/ })).toBeChecked();
    // 300×200 pt a 1:50 cubren 5.29 × 3.53 m.
    await expect(hoja.getByTestId('cobertura-de-la-hoja')).toContainText('5.29');

    // --- 2. No se aplicó sola ------------------------------------------------------------------------------
    expect(await escala()).toBeNull();

    // --- 3. Al confirmar queda calibrado -------------------------------------------------------------------
    await hoja.getByRole('button', { name: 'Aplicar esta escala' }).click();
    await expect(page.getByRole('status').filter({ hasText: 'Escala aplicada' })).toBeVisible();
    await expect.poll(async () => Number(await escala())).toBeCloseTo((0.0254 / 72) * 25, 5);

    // --- 4. Un plano que no es PDF no la ofrece --------------------------------------------------------------
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${dwg.id}`);
    await expect(funciones.getByRole('button', { name: 'Proponer la escala' })).toBeDisabled();
  });

  async function obraConPdf(request: Parameters<typeof llamarApi>[0], prefijo: string) {
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `${prefijo}-${Date.now().toString(36).toUpperCase()}${Math.floor(Math.random() * 1296).toString(36).toUpperCase()}`,
    });
    const plano = await crearPlanoSinEscala(request, obra.id, { nombre: 'Con escala', archivo_url: 'e2e/escala.pdf' });
    return { obra, plano };
  }

  async function servirPdf(page: Parameters<typeof entrarComo>[0], cuerpo: string) {
    await page.route('**/api/v1/planos/*/archivo', (ruta) =>
      ruta.fulfill({ json: { url: 'http://127.0.0.1:5173/__e2e/escala.pdf', expira_en_segundos: 900, expira_en: new Date(Date.now() + 900_000).toISOString() } }),
    );
    await page.route('**/__e2e/escala.pdf', (ruta) => ruta.fulfill({ contentType: 'application/pdf', body: cuerpo }));
  }

  const escalaDe = async (request: Parameters<typeof llamarApi>[0], obraId: string, planoId: string) =>
    (await llamarApi<{ id: string; escala_m_por_unidad: string | null }[]>(request, 'control', 'GET', `/obras/${obraId}/planos`)).find((p) => p.id === planoId)?.escala_m_por_unidad ?? null;

  test('al abrir un PDF sin escala se propone en el aviso, con su confianza, y rechazarla no cambia nada', async ({ page, request }) => {
    const { obra, plano } = await obraConPdf(request, 'EPR');
    await servirPdf(page, PDF);
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    const propuesta = page.getByTestId('propuesta-de-escala');
    await expect(propuesta).toBeVisible();
    await expect(page.getByTestId('propuesta-de-escala-valor')).toContainText('1:50');
    await expect(page.getByTestId('propuesta-de-escala-confianza')).toHaveAttribute('data-nivel', 'alta');
    // Solo propone: el plano sigue sin escala y el aviso del gate sigue ahí.
    expect(await escalaDe(request, obra.id, plano.id)).toBeNull();
    await expect(page.getByTestId('aviso-sin-escala')).toBeVisible();

    await page.getByTestId('rechazar-escala-propuesta').click();
    await expect(propuesta).toHaveCount(0);
    expect(await escalaDe(request, obra.id, plano.id)).toBeNull();
    await expect(page.getByTestId('aviso-sin-escala')).toBeVisible();
    await expect(page.getByTestId('calibrar-escala-aviso')).toBeVisible();
  });

  test('aceptar la propuesta calibra el plano por el mismo camino y quita el aviso', async ({ page, request }) => {
    const { obra, plano } = await obraConPdf(request, 'EPA');
    await servirPdf(page, PDF);
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    await page.getByTestId('aceptar-escala-propuesta').click();
    await expect(page.getByRole('status').filter({ hasText: 'Escala aplicada' })).toBeVisible();
    await expect.poll(async () => Number(await escalaDe(request, obra.id, plano.id))).toBeCloseTo((0.0254 / 72) * 25, 5);
    await expect(page.getByTestId('aviso-sin-escala')).toHaveCount(0);
    await expect(page.getByTestId('propuesta-de-escala')).toHaveCount(0);
  });

  test('si la hoja no dice escala no hay propuesta y el aviso queda como siempre; un plano ya calibrado no propone', async ({ page, request }) => {
    const { obra, plano } = await obraConPdf(request, 'EPN');
    await servirPdf(page, PDF.replace('(ESC. 1:50)', '(PLANTA BAJA)'));
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    await expect(page.getByTestId('aviso-sin-escala')).toBeVisible();
    await expect(page.getByTestId('propuesta-de-escala')).toHaveCount(0);

    // Con escala ya puesta (aunque la hoja diga otra cosa) no se propone ni se pisa.
    const { obra: obra2, plano: plano2 } = await obraConPdf(request, 'EPC');
    await llamarApi(request, 'control', 'PUT', `/planos/${plano2.id}/escala`, { punto_a: [0, 0], punto_b: [1, 0], distancia_m: '1' });
    await page.unroute('**/__e2e/escala.pdf');
    await page.route('**/__e2e/escala.pdf', (ruta) => ruta.fulfill({ contentType: 'application/pdf', body: PDF }));
    await page.goto(`/cuantificador?obra=${obra2.id}&plano=${plano2.id}`);
    await expect(page.getByTestId('propuesta-de-escala')).toHaveCount(0);
    expect(Number(await escalaDe(request, obra2.id, plano2.id))).toBe(1);
  });
});
