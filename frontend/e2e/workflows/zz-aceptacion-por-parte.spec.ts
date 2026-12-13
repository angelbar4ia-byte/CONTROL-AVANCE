import { entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * Aceptación por parte con resumen de diferencias (fase 4.1 del reordenamiento del Cuantificador; D-659 §4).
 *
 * «Comprobar» contra un prototipo compartido: medir NO mueve el presupuesto. En la pestaña Presupuesto del cuantificador cada parte dice qué sube, qué baja y cuánto cambia su
 * importe; se acepta por separado al enviarla a presupuesto:
 *
 *  1. Medir una actividad deja el presupuesto igual, y la parte avisa que tiene diferencias por aceptar.
 *  2. «Revisar y enviar» abre el resumen: lo que sube, el importe antes y después, y que aceptar crea el árbol propio de la obra (es la primera vez que cambia lo del prototipo).
 *  3. Al aceptar, lo medido pasa a la cantidad base, la parte queda en presupuesto, la obra tiene su árbol propio y la aceptación queda registrada con sus renglones.
 *  4. Una parte que ya se envió no se vuelve a aceptar sin devolverla.
 *
 * Es una obra nueva por corrida (árbol compartido de CAS-E2E): no consume obras de la semilla.
 */

test.describe('Aceptación por parte · resumen de diferencias', () => {
  test.setTimeout(150_000);

  test('medir no mueve el presupuesto; aceptar la parte sí, con su resumen, y crea el árbol propio', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
      clave: `ACE-${sufijo}`,
    });
    const actividades = async () =>
      llamarApi<{ id: string; cant_base: string; concepto_clave: string; precio_unitario: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    const antes = await actividades();
    const medida = antes.find((a) => a.concepto_clave === 'E2E-EXC')!;
    const base = Number(medida.cant_base);
    const { partes } = await llamarApi<{ partes: { clave: string; nombre: string; actividad_ids: string[] }[] }>(request, 'control', 'GET', `/obras/${obra.id}/partes`);
    const parte = partes.find((p) => p.actividad_ids.includes(medida.id))!;
    expect((await llamarApi<{ propio: boolean }>(request, 'control', 'GET', `/obras/${obra.id}/arbol`)).propio).toBe(false);

    // --- 1. Se mide: el presupuesto no se mueve --------------------------------------------------------------
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Planta baja', archivo_url: 'planos/pb.dwg' });
    await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/trazos`, {
      version_plano: 1,
      fuente: 'dwg',
      geometria_wkt: 'POLYGON((0 0, 20 0, 20 10, 0 10, 0 0))', // 200 m²
      enlaces: [{ actividad_id: medida.id, medida: 'area', factor: '1' }],
    });
    expect(Number((await actividades()).find((a) => a.id === medida.id)!.cant_base)).toBe(base);

    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}`);
    const region = page.getByRole('region', { name: 'Partes del presupuesto' });
    await expect(region).toContainText('diferencias por aceptar');
    await expect(region).toContainText(parte.nombre);

    // --- 2. El resumen de diferencias, antes de aceptar ---------------------------------------------------------
    await region.getByRole('button', { name: `Revisar diferencias y enviar ${parte.nombre}` }).click();
    const dialogo = page.getByRole('dialog', { name: 'Aceptar lo medido y enviar a presupuesto' });
    const resumen = dialogo.getByRole('region', { name: `Diferencias de ${parte.nombre}` });
    await expect(resumen).toContainText('1 sube');
    await expect(resumen).toContainText('se crea el árbol propio de la obra');
    await resumen.getByRole('button', { name: 'Ver el renglón que cambia' }).click();
    const tabla = resumen.getByRole('table');
    await expect(tabla).toContainText('E2E-EXC');
    await expect(tabla).toContainText('200');

    // --- 3. Se acepta: lo medido pasa al presupuesto y queda registrado ----------------------------------------------
    await dialogo.getByRole('textbox', { name: 'Anotación (queda en la bitácora)' }).fill('Comprobado en plano');
    await dialogo.getByRole('button', { name: `Aceptar y enviar ${parte.nombre}` }).click();
    await expect(dialogo.getByRole('status')).toContainText('se aceptó y se envió');
    await dialogo.getByRole('button', { name: 'Cerrar', exact: true }).last().click();

    expect(Number((await actividades()).find((a) => a.id === medida.id)!.cant_base)).toBe(200);
    expect((await llamarApi<{ propio: boolean }>(request, 'control', 'GET', `/obras/${obra.id}/arbol`)).propio).toBe(true);
    const aceptaciones = await llamarApi<
      { clave: string; nota: string | null; n_cambios: number; arbol_clonado_de: string | null; lineas: { cant_antes: string; cant_despues: string; concepto_clave: string }[] }[]
    >(request, 'control', 'GET', `/obras/${obra.id}/partes/aceptaciones`);
    expect(aceptaciones).toHaveLength(1);
    expect(aceptaciones[0]).toMatchObject({ clave: parte.clave, nota: 'Comprobado en plano', n_cambios: 1 });
    expect(aceptaciones[0]!.arbol_clonado_de).not.toBeNull();
    expect(aceptaciones[0]!.lineas.map((l) => [l.concepto_clave, Number(l.cant_antes), Number(l.cant_despues)])).toEqual([['E2E-EXC', base, 200]]);
    const estado = (await llamarApi<{ partes: { clave: string; estado: string }[] }>(request, 'control', 'GET', `/obras/${obra.id}/partes`)).partes.find((p) => p.clave === parte.clave)!;
    expect(estado.estado).toBe('enviada_presupuesto');

    // --- 4. Ya enviada, no se acepta de nuevo sin devolverla ------------------------------------------------------------
    await page.reload();
    await expect(page.getByRole('region', { name: 'Partes del presupuesto' })).toContainText('nada por aceptar');
    await expect(page.getByRole('button', { name: `Revisar diferencias y enviar ${parte.nombre}` })).toHaveCount(0);
  });

  test('el residente ve las diferencias pero no puede enviar a presupuesto', async ({ page, request }) => {
    const obras = await llamarApi<{ id: string; clave: string }[]>(request, 'residente', 'GET', '/obras');
    const obra = obras.find((o) => o.clave === 'OBRA-G');
    expect(obra, 'OBRA-G existe (¿se sembró?)').toBeDefined();
    const diferencias = await llamarApi<{ aceptable: boolean }[]>(request, 'residente', 'GET', `/obras/${obra!.id}/partes/diferencias`);
    expect(diferencias.length).toBeGreaterThan(0);
    await entrarComo(page, 'residente');
    await page.goto(`/cuantificador?obra=${obra!.id}`);
    await expect(page.getByRole('region', { name: 'Partes del presupuesto' })).toBeVisible();
    await expect(page.getByRole('button', { name: /^Revisar diferencias y enviar/ })).toHaveCount(0);
  });
});
