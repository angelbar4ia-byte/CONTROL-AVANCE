import { cajaEstable, entrarComo, expect, llamarApi, solicitarApi, test } from '../infraestructura';

/**
 * Aviso de parte ya aceptada y «Ver en el plano» en la bandeja de Control (fase S2.5, D-660).
 *
 * La solicitud **convive** con una parte ya aceptada: no la reabre ni cambia su estado.
 *
 *  1. Se arma una parte aceptada: Control manda a presupuesto, autoriza y valida (la parte llega a
 *     «autorizada»).
 *  2. El **residente** marca sobre el plano más cantidad de una actividad de esa parte y un trabajo
 *     fuera de catálogo (que no es de ninguna parte), y envía.
 *  3. **Control de obra** abre la línea en su bandeja: la del plano de una parte aceptada trae el
 *     aviso («ya está autorizada, convive, no la reabre»); la fuera de catálogo, no. Cada línea con
 *     marcas tiene «Ver en el plano», que abre el Cuantificador en ese plano con las marcas de esa
 *     línea, **solo lectura** (Control no marca ni ve la pestaña «Solicitud»).
 *  4. Al autorizar, el aviso se ve en el diálogo; la parte sigue autorizada y solo sube el techo.
 *
 * Es una obra nueva por corrida.
 */

test.describe('Solicitud de cambio · aviso de parte aceptada y «Ver en el plano»', () => {
  test.setTimeout(120_000);

  test('la solicitud convive con la parte aceptada y Control ve sus marcas en el plano', async ({ browser, request }) => {
    const clave = `AVP-${Date.now().toString(36).toUpperCase()}`;
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
    const unidades = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/unidades');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
      clave,
    });
    type Actividad = { id: string; concepto_clave: string | null; cant_base: string; cant_autorizada: string | null };
    const actividades = () => llamarApi<Actividad[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    const excavacion = (await actividades()).find((a) => a.concepto_clave === 'E2E-EXC')!;
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, {
      nombre: 'Aviso de parte',
      archivo_url: 'planos/aviso.dwg',
    });
    const trazos = () =>
      llamarApi<{ features: unknown[] }>(request, 'control', 'GET', `/planos/${plano.id}/trazos`).then((t) => t.features.length);
    const trazosAntes = await trazos();

    // --- 1. Se arma una parte aceptada ---------------------------------------------------
    for (const accion of ['enviar_a_presupuesto', 'autorizar', 'validar']) {
      await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/partes/transicion`, { accion, todas: true });
    }
    type Partes = { partes: { clave: string; nombre: string; estado: string; actividad_ids: string[] }[] };
    const partes = () => llamarApi<Partes>(request, 'control', 'GET', `/obras/${obra.id}/partes`).then((p) => p.partes);
    const parte = (await partes()).find((p) => p.actividad_ids.includes(excavacion.id))!;
    expect(parte.estado).toBe('autorizada');

    // --- 2. El residente marca en el plano y envía ---------------------------------------
    const rect = (x1: number, y1: number, x2: number, y2: number) =>
      `POLYGON((${x1} ${y1},${x2} ${y1},${x2} ${y2},${x1} ${y2},${x1} ${y1}))`;
    const marcar = async (objetivo: object, wkt: string) => {
      const r = await solicitarApi(request, 'residente', 'POST', `/planos/${plano.id}/marcas-de-solicitud`, {
        objetivo, geometria_wkt: wkt, medida: 'area', factor: '1',
      });
      expect(r.status()).toBe(201);
      return (await r.json()) as { solicitud_id: string; cantidad_medida: string; total_pedido: string };
    };
    const enExcavacion = await marcar({ tipo: 'extra_catalogo', actividad_id: excavacion.id }, rect(0, 0, 10, 6));
    await marcar(
      { tipo: 'fuera_catalogo', descripcion: 'Demoler muro que el proyecto no traía', unidad_id: unidades.find((u) => u.clave === 'm2')!.id },
      rect(0, 20, 3, 23),
    );
    const solicitudId = enExcavacion.solicitud_id;
    const agrega = Number(enExcavacion.cantidad_medida);
    expect(agrega).toBeGreaterThan(0);
    const borrador = await llamarApi<{ renglones: { id: string; descripcion: string }[] }>(
      request, 'residente', 'GET', `/obras/${obra.id}/solicitud-borrador`,
    );
    const guardada = await solicitarApi(request, 'residente', 'PATCH', `/solicitudes-cambio/${solicitudId}/borrador`, {
      motivo: 'El plano trae más excavación y un muro que el proyecto no traía',
      lineas: borrador.renglones.map((r) => ({ linea_id: r.id, justificacion: `Marcado sobre el plano: ${r.descripcion}` })),
    });
    expect(guardada.status()).toBe(204);
    const enviada = await solicitarApi(request, 'residente', 'POST', `/solicitudes-cambio/${solicitudId}/enviar`);
    expect(enviada.status()).toBe(204);

    // --- 3. Control ve el aviso y abre el plano -------------------------------------------
    const control = await (await browser.newContext()).newPage();
    await entrarComo(control, 'control');
    await control.goto('/solicitudes-cambio');
    const fila = control.getByRole('row', { name: new RegExp(`${clave}.*más excavación`) });
    await fila.getByRole('button', { name: /^Líneas de/ }).click();
    const lineas = control.getByTestId('linea-de-solicitud');
    await expect(lineas).toHaveCount(2);
    const deLaParte = lineas.filter({ hasText: 'E2E-EXC' });
    const fuera = lineas.filter({ hasText: 'Demoler muro que el proyecto no traía' });
    const aviso = deLaParte.getByTestId('aviso-de-parte');
    await expect(aviso).toContainText('ya está autorizada');
    await expect(aviso).toContainText('convive con lo aceptado');
    await expect(aviso).toContainText('no la reabre');
    await expect(fuera.getByTestId('aviso-de-parte'), 'lo fuera de catálogo no es de ninguna parte').toHaveCount(0);
    await expect(control.getByTestId('aviso-de-parte')).toHaveCount(1);

    // «Ver en el plano» abre el Cuantificador con las marcas de ESA línea, solo lectura.
    await expect(control.getByTestId('ver-en-el-plano')).toHaveCount(2);
    await deLaParte.getByTestId('ver-en-el-plano').click();
    await expect(control).toHaveURL(new RegExp(`/cuantificador\\?obra=${obra.id}&plano=${plano.id}&solicitud=${solicitudId}&linea=`));
    const banner = control.getByTestId('banner-marcas-de-solicitud');
    await expect(banner).toContainText('solo lectura');
    await expect(banner).toContainText('1 en este plano');
    await expect(control.getByRole('tab', { name: 'Solicitud' })).toHaveCount(0);
    await expect(control.getByRole('button', { name: 'Quitar' })).toHaveCount(0); // las marcas no se deshacen desde aquí
    // El visor pinta la marca (capa propia) sin crear trazos.
    const lienzo = control.getByRole('img', { name: 'Plano con sus trazos' });
    await expect(lienzo).toBeVisible();
    await cajaEstable(control, lienzo);
    expect(await trazos()).toBe(trazosAntes);

    // --- 4. Autorizar: la parte sigue aceptada ---------------------------------------------
    await control.goto('/solicitudes-cambio');
    await control.getByRole('row', { name: new RegExp(`${clave}.*más excavación`) }).getByRole('button', { name: 'Autorizar' }).click();
    const dialogo = control.getByRole('dialog', { name: 'Autorizar solicitud de cambio' });
    await expect(dialogo.getByTestId('aviso-de-parte')).toHaveCount(1);
    await dialogo.getByLabel('Causa', { exact: true }).selectOption('omision_de_proyecto'); // el residente no propuso ninguna
    await dialogo.getByLabel('Impacto').fill('Sube el costo final; lo paga la empresa');
    await dialogo.getByLabel('Orden de cambio').fill('OC-E2E-AVP-1');
    await dialogo.getByLabel(/^Precio de la línea \d \(lo fija Control\)/).fill('275');
    await dialogo.getByRole('button', { name: 'Autorizar', exact: true }).click();
    await expect(control.getByRole('status').first()).toContainText('autorizada');

    const subida = (await actividades()).find((a) => a.id === excavacion.id)!;
    expect(Number(subida.cant_base)).toBe(Number(excavacion.cant_base)); // la base no se toca
    expect(Number(subida.cant_autorizada)).toBeCloseTo(Number(excavacion.cant_base) + agrega, 4);
    // Convive: la parte no se reabrió ni cambió de estado, y no nació ningún trazo.
    expect((await partes()).find((p) => p.clave === parte.clave)!.estado).toBe('autorizada');
    expect(await trazos()).toBe(trazosAntes);
  });
});
