import { entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * Prototipo nuevo desde lo medido en una obra (fase 4.3 del reordenamiento del Cuantificador; D-659 §3; Escenario 5).
 *
 *  1. Control de obra crea una obra de diseño que parte de CAS-E2E (su versión vigente) y termina en un prototipo NUEVO con clave propia.
 *  2. El panel «Diseño de prototipo» del cuantificador dice de dónde parte, a dónde llega y que el prototipo no se puede publicar mientras haya partes sin autorizar.
 *  3. Se mide, se acepta la parte desde la interfaz (lo medido sustituye lo heredado y la diferencia queda a la vista) y se autoriza el resto.
 *  4. Con todo autorizado se publica: nace el prototipo nuevo (versión 1.0) con lo medido, y CAS-E2E no cambia.
 *
 * Es un prototipo nuevo por corrida (clave con sufijo): no cambia los prototipos compartidos de la semilla.
 */

test.describe('Prototipo nuevo desde una obra de diseño', () => {
  test.setTimeout(150_000);

  test('se mide, se autoriza todo y se publica el prototipo nuevo; el de origen no cambia', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const claveNueva = `PN-${sufijo}`;
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const origen = prototipos.find((p) => p.clave === 'CAS-E2E')!;
    const nodosOrigen = async () =>
      JSON.stringify(await llamarApi<unknown[]>(request, 'control', 'GET', `/prototipos/${origen.id}/nodos`));
    const nodosAntes = await nodosOrigen();

    // --- 1. La obra de diseño -------------------------------------------------------------------------------
    const creada = await llamarApi<{ obra_id: string; destino: string; partidas_heredadas: number }>(request, 'control', 'POST', '/obras/diseno-de-prototipo', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      clave: `DIS-${sufijo}`,
      prototipo_id: origen.id,
      destino: 'nuevo',
      clave_nuevo: claveNueva,
      nombre_nuevo: `Prototipo nuevo ${sufijo}`,
    });
    expect(creada.destino).toBe('nuevo');
    expect(creada.partidas_heredadas).toBeGreaterThan(0);
    const obra = creada.obra_id;
    const actividades = async () =>
      llamarApi<{ id: string; cant_base: string; concepto_clave: string }[]>(request, 'control', 'GET', `/obras/${obra}/actividades`);
    const medida = (await actividades()).find((a) => a.concepto_clave === 'E2E-EXC')!;
    const heredada = Number(medida.cant_base);

    // --- 2. El panel: no se publica con partes sin autorizar --------------------------------------------------------
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra}`);
    const panel = page.getByRole('region', { name: 'Diseño de prototipo' });
    await expect(panel).toContainText('CAS-E2E');
    await expect(panel).toContainText(claveNueva);
    await expect(panel.getByTestId('diseno-motivo')).toContainText('partes');
    await expect(panel.getByRole('button', { name: 'Publicar el prototipo' })).toBeDisabled();

    // --- 3. Se mide y se acepta la parte; lo heredado queda sustituido -----------------------------------------------
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra}/planos`, { nombre: 'Planta baja', archivo_url: 'planos/pb.dwg' });
    await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/trazos`, {
      version_plano: 1,
      fuente: 'dwg',
      geometria_wkt: 'POLYGON((0 0, 20 0, 20 10, 0 10, 0 0))', // 200 m²
      enlaces: [{ actividad_id: medida.id, medida: 'area', factor: '1' }],
    });
    await page.reload();
    const partesRegion = page.getByRole('region', { name: 'Partes del presupuesto' });
    const { partes } = await llamarApi<{ partes: { clave: string; nombre: string; actividad_ids: string[] }[] }>(request, 'control', 'GET', `/obras/${obra}/partes`);
    const parte = partes.find((p) => p.actividad_ids.includes(medida.id))!;
    await partesRegion.getByRole('button', { name: `Revisar diferencias y enviar ${parte.nombre}` }).click();
    const dialogo = page.getByRole('dialog', { name: 'Aceptar lo medido y enviar a presupuesto' });
    await dialogo.getByRole('button', { name: `Aceptar y enviar ${parte.nombre}` }).click();
    await expect(dialogo.getByRole('status')).toContainText('se aceptó y se envió');
    await dialogo.getByRole('button', { name: 'Cerrar', exact: true }).last().click();
    expect(Number((await actividades()).find((a) => a.id === medida.id)!.cant_base)).toBe(200);
    expect(heredada).not.toBe(200);

    // El resto de las partes se envía y todas se autorizan (Control de obra autoriza desde su bandeja).
    const claves = partes.map((p) => p.clave);
    for (const accion of ['enviar_a_presupuesto', 'autorizar', 'validar']) {
      const pendientes = (await llamarApi<{ partes: { clave: string; estado: string }[] }>(request, 'control', 'GET', `/obras/${obra}/partes`)).partes
        .filter((p) => claves.includes(p.clave))
        .filter((p) => (accion === 'enviar_a_presupuesto' ? p.estado === 'cuantificando' : accion === 'autorizar' ? p.estado === 'enviada_presupuesto' : p.estado === 'por_validar'))
        .map((p) => p.clave);
      if (pendientes.length > 0) await llamarApi(request, 'control', 'POST', `/obras/${obra}/partes/transicion`, { accion, claves: pendientes });
    }

    // --- 4. Se publica ------------------------------------------------------------------------------------------------
    await page.reload();
    await expect(panel.getByTestId('diseno-sustitucion')).toContainText('sustituidos');
    await expect(panel.getByTestId('diseno-motivo')).toContainText('Todas las partes están autorizadas');
    const publicar = panel.getByRole('button', { name: 'Publicar el prototipo' });
    await expect(publicar).toBeEnabled();
    await publicar.click();
    await expect(panel.getByTestId('diseno-publicado')).toContainText(`Publicado como ${claveNueva} versión 1.0`);

    const despues = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const nuevo = despues.find((p) => p.clave === claveNueva);
    expect(nuevo, 'el prototipo nuevo existe').toBeDefined();
    const versiones = await llamarApi<{ versiones: { etiqueta: string }[] }>(request, 'control', 'GET', `/prototipos/${nuevo!.id}/versiones`);
    expect(versiones.versiones.map((v) => v.etiqueta)).toEqual(['1.0']);
    expect(await nodosOrigen()).toBe(nodosAntes);
  });

  test('el residente no ve el botón de publicar', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
    const creada = await llamarApi<{ obra_id: string }>(request, 'control', 'POST', '/obras/diseno-de-prototipo', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      clave: `DIR-${sufijo}`,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      destino: 'nuevo',
      clave_nuevo: `PR-${sufijo}`,
      nombre_nuevo: `Prototipo ${sufijo}`,
      residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
    });
    await entrarComo(page, 'residente');
    await page.goto(`/cuantificador?obra=${creada.obra_id}`);
    await expect(page.getByRole('region', { name: 'Diseño de prototipo' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Publicar el prototipo' })).toHaveCount(0);
  });
});
