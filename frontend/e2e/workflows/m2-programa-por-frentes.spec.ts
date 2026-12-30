import { entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * El programa de la obra por frentes (0045): Control de obra dice qué etapas lleva cada frente y el
 * programa se acomoda solo.
 *
 *  1. Sin repartir, el programa lo dice y lleva a «Frentes de obra», que está en su menú.
 *  2. Al marcar la etapa, sus actividades salen en ese frente, bajo su etapa y en el orden de la obra.
 *  3. El encabezado del frente dice cuándo empieza y termina, cuánto lleva y quién lo hace. Al
 *     contratarlo desde otra pantalla cambia sin recargar, y el Residente lee lo mismo. «Fin
 *     programado» dice la misma fecha.
 *  4. Con más de 80 renglones ninguno se encima con el siguiente.
 *
 * Usa un frente propio y al final suelta la etapa: la comparten los demás recorridos.
 */
test('el programa de la obra se acomoda por frentes', async ({ browser, page, request }) => {
  test.setTimeout(90_000);
  const sufijo = Date.now().toString(36).toUpperCase();
  const clave = `FRE-${sufijo}`;
  const lista = <T,>(ruta: string) => llamarApi<T[]>(request, 'control', 'GET', ruta);
  const clusters = await lista<{ id: string; clave: string }>('/clusters');
  const prototipos = await lista<{ id: string; clave: string }>('/prototipos');
  const usuarios = await lista<{ id: string; nombre: string }>('/usuarios');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
    clave,
  });
  await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/iniciar`, { fecha: '2031-03-03' });
  const frente = await llamarApi<{ id: string }>(request, 'control', 'POST', '/frentes', {
    clave: `F${sufijo}`,
    nombre: 'Obra gruesa',
    orden: 99,
  });
  /** Por el menú, sin recargar: lo que cambió en otra pantalla tiene que verse. */
  const abrirPorElMenu = async () => {
    await page.getByRole('navigation').getByRole('link', { name: 'Ruta crítica' }).click();
    await page.getByLabel('Obra', { exact: true }).selectOption({ label: clave });
  };

  try {
    // --- 1. Lo que falta por repartir -------------------------------------------
    await entrarComo(page, 'control');
    await page.goto('/ruta-critica');
    await page.getByLabel('Obra', { exact: true }).selectOption({ label: clave });
    await expect(page.getByRole('note')).toContainText('sin frente');
    await page.getByRole('note').getByRole('link', { name: 'Frentes de obra' }).click();
    await expect(page.getByRole('heading', { name: 'Frentes de obra' })).toBeVisible();
    await expect(
      page.getByRole('navigation').getByRole('link', { name: 'Frentes de obra' }),
    ).toBeVisible();

    // --- 2. La etapa en su frente ------------------------------------------------
    await page.getByRole('button', { name: new RegExp(`F${sufijo}`) }).click();
    await page.getByLabel('Cimentación').check();
    await page.getByRole('button', { name: 'Guardar mapeo' }).click();
    await expect(page.getByText('Mapeo guardado')).toBeVisible();

    await abrirPorElMenu();
    const encabezado = page.getByRole('heading', { level: 3 });
    await expect(encabezado).toHaveText([/Obra gruesa/]);
    await expect(page.getByRole('heading', { level: 4 })).toHaveCount(1);
    await expect(page.getByRole('note')).toHaveCount(0);
    const orden = await page.locator('.gantt__label > span:first-child').allTextContents();
    expect(orden.findIndex((n) => n.startsWith('Excavación'))).toBeLessThan(
      orden.findIndex((n) => n.startsWith('Plantilla')),
    );

    // --- 3. Lo que dice el encabezado --------------------------------------------------
    const { nodos } = await llamarApi<{ nodos: { nodo_id: string; nombre: string }[] }>(
      request, 'control', 'GET', `/obras/${obra.id}/programa/arbol`,
    );
    const etapa = nodos.find((n) => n.nombre === 'Cimentación')!.nodo_id;
    await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/programa/nodos/${etapa}`, {
      duracion_dias: 12,
      fecha_inicio: '2031-04-01',
    });
    const contratista = await llamarApi<{ id: string }>(request, 'control', 'POST', '/contratistas', {
      clave: `CF-${sufijo}`,
      razon_social: `Contratista ${sufijo}`,
    });
    await expect(encabezado).toContainText('Sin contratista');
    await page.getByRole('navigation').getByRole('link', { name: 'Cuadrillas por frente' }).click();
    await expect(page.getByRole('heading', { level: 1, name: 'Cuadrillas por frente' })).toBeVisible();
    await llamarApi(request, 'control', 'PUT', `/obras/${obra.id}/planeacion/frentes/${frente.id}`, {
      contratista_id: contratista.id,
    });
    await abrirPorElMenu();
    await expect(encabezado).toContainText(`Contratista: Contratista ${sufijo}`);
    await expect(encabezado).toContainText('01 abr 31 → 13 abr 31 · avance 0.0%');
    // La ruta crítica termina donde se programó, no donde habría cerrado desde el arranque.
    await expect(page.locator('.kpi', { hasText: 'Fin programado' })).toContainText('13 abr 31');
    await expect(page.getByRole('button', { name: /^Cimiento/ })).toContainText('01 abr 31 →');

    const residente = await (await browser.newContext()).newPage();
    await entrarComo(residente, 'residente');
    await residente.goto('/ruta-critica');
    await residente.getByLabel('Obra', { exact: true }).selectOption({ label: clave });
    // El encabezado y cada renglón, con sus fechas.
    const enPantalla = await page.locator('.gantt__label').allTextContents();
    await expect(residente.locator('.gantt__label')).toHaveText(enPantalla);

    // --- 4. Una obra grande ---------------------------------------------------------
    type Lectura = { actividades: { id?: string; actividad_id?: string }[] };
    await page.route(/\/obras\/[^/]+\/(programa|ruta-critica)(\?|$)/, async (ruta) => {
      const respuesta = await ruta.fetch();
      const cuerpo = (await respuesta.json()) as Lectura;
      const actividades = Array.from({ length: 60 }, (_, i) =>
        cuerpo.actividades.map((a) => ({
          ...a,
          id: `${a.id ?? a.actividad_id}-${i}`,
          actividad_id: `${a.id ?? a.actividad_id}-${i}`,
        })),
      ).flat();
      await ruta.fulfill({ response: respuesta, json: { ...cuerpo, actividades } });
    });
    await page.reload();
    await page.getByLabel('Obra', { exact: true }).selectOption({ label: clave });
    const renglones = page.locator('.gantt__row, .gantt__group');
    await expect(renglones.nth(5)).toBeVisible();
    const encimados = () =>
      renglones.evaluateAll((nodos) => {
        const cajas = nodos.map((n) => n.getBoundingClientRect()).sort((a, b) => a.top - b.top);
        return cajas.filter((caja, i) => i > 0 && caja.top < cajas[i - 1]!.bottom - 1).length;
      });
    await expect.poll(encimados).toBe(0);
    await page.locator('.gantt').evaluate((caja) => caja.scrollTo(0, caja.scrollHeight / 2));
    await expect.poll(encimados).toBe(0);
  } finally {
    await llamarApi(request, 'control', 'PUT', `/frentes/${frente.id}/etapas`, { etapa_ids: [] });
    await llamarApi(request, 'control', 'PATCH', `/frentes/${frente.id}`, { estatus: 'inactivo' });
  }
});
