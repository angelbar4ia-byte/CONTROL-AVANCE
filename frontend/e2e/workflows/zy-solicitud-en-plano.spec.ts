import { cajaEstable, entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * Solicitud de cambio desde el Cuantificador (fase S2, D-660): el residente marca sobre el plano lo que
 * pide y Control de obra lo autoriza con efecto.
 *
 *  1. El **residente** abre la pestaña «Solicitud» (solo él la ve), elige la actividad y marca un rectángulo
 *     sobre el plano. La marca cae en el borrador de la solicitud con su cantidad medida; **el proyecto no
 *     cambia**: no nace ningún trazo ni cambia la cantidad medida de la actividad.
 *  2. Dice por qué y envía. Control de obra la ve en su bandeja y la autoriza (causa, impacto y orden de cambio):
 *     sube el techo autorizado de la actividad en lo marcado y `cant_base` no se toca.
 *  3. Control de obra no ve la pestaña «Solicitud».
 *
 * Es una obra nueva por corrida.
 */

test.describe('Solicitud de cambio desde el plano · marcar, enviar y autorizar', () => {
  test.setTimeout(120_000);

  test('el residente marca en el plano, el proyecto no cambia y Control autoriza con efecto', async ({ browser, request }) => {
    const clave = `SPL-${Date.now().toString(36).toUpperCase()}`;
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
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
      nombre: 'Solicitud',
      archivo_url: 'planos/solicitud.dwg',
    });
    const medida = async () => {
      const nodos = await llamarApi<{ nodo_id: string; cantidad_medida: string }[]>(
        request, 'control', 'GET', `/obras/${obra.id}/cuantificacion`,
      );
      return Number(nodos.find((n) => n.nodo_id === excavacion.id)?.cantidad_medida ?? 0);
    };
    const trazos = () =>
      llamarApi<{ features: unknown[] }>(request, 'control', 'GET', `/planos/${plano.id}/trazos`).then((t) => t.features.length);
    const medidaAntes = await medida();
    const trazosAntes = await trazos();

    // --- 1. El residente marca sobre el plano -----------------------------------
    const residente = await (await browser.newContext()).newPage();
    await entrarComo(residente, 'residente');
    await residente.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    await residente.getByRole('tab', { name: 'Solicitud' }).click();
    await expect(residente.getByTestId('banner-modo-solicitud')).toContainText('no cambia el proyecto');
    // En modo Solicitud no hay herramientas que cambien el proyecto.
    await expect(residente.getByRole('button', { name: 'Borrar' })).toHaveCount(0);

    // Sin decir qué se pide, marcar avisa y no guarda nada.
    const barra = residente.getByRole('region', { name: 'Paletas de herramientas' });
    const lienzo = residente.getByRole('img', { name: 'Plano con sus trazos' });
    const c = await cajaEstable(residente, lienzo);
    const clic = (fx: number, fy: number) => residente.mouse.click(c.x + c.width * fx, c.y + c.height * fy);
    const rectangulo = async (x1: number, y1: number, x2: number, y2: number) => {
      await barra.getByRole('button', { name: 'Rectángulo', exact: true }).click();
      await clic(x1, y1);
      await clic(x2, y2);
    };
    await rectangulo(0.1, 0.1, 0.2, 0.2);
    await expect(residente.getByRole('status')).toContainText('Elige la actividad');
    await expect(residente.getByTestId('diferencia-de-solicitud')).toHaveCount(0);

    // Con la actividad elegida, el rectángulo es una marca de la solicitud.
    await residente.getByLabel('Actividad de la que pides más').selectOption(excavacion.id);
    await rectangulo(0.4, 0.3, 0.55, 0.45);
    await expect(residente.getByRole('status')).toContainText('Marca guardada en la solicitud');
    const diferencia = residente.getByTestId('diferencia-de-solicitud');
    await expect(diferencia).toContainText('E2E-EXC');
    await expect(diferencia).toContainText('1 marca');

    // El proyecto no cambió: ni trazos ni cantidad medida ni techo.
    expect(await trazos()).toBe(trazosAntes);
    expect(await medida()).toBe(medidaAntes);
    expect((await actividades()).find((a) => a.id === excavacion.id)!.cant_autorizada).toBeNull();

    // Otra marca de lo mismo suma en la misma línea.
    await rectangulo(0.6, 0.55, 0.8, 0.75);
    await expect(diferencia).toContainText('2 marcas');

    const borrador = await llamarApi<{
      solicitud: { id: string };
      renglones: { proyecto: string; agrega: string; con_solicitud: string }[];
    }>(request, 'residente', 'GET', `/obras/${obra.id}/solicitud-borrador`);
    expect(borrador.renglones).toHaveLength(1);
    const agrega = Number(borrador.renglones[0]!.agrega);
    expect(agrega).toBeGreaterThan(0);
    const total = Number(borrador.renglones[0]!.con_solicitud);
    expect(total).toBeCloseTo(Number(borrador.renglones[0]!.proyecto) + agrega, 4);

    // Sin motivo y sin justificación no se envía.
    const enviar = residente.getByRole('button', { name: 'Enviar a Control de obra' });
    await expect(enviar).toBeDisabled();
    await residente.getByLabel('Por qué hace falta').fill('El plano trae una excavación que el catálogo no contó');
    await expect(enviar).toBeDisabled();
    await residente.getByLabel('Causa propuesta').selectOption('omision_de_presupuesto');
    await residente.getByLabel(/^Por qué:/).fill('Marcado sobre el plano');
    await expect(enviar).toBeEnabled();
    await enviar.click();
    await expect(residente.getByRole('status')).toContainText('Solicitud enviada');
    await expect(residente.getByTestId('diferencia-de-solicitud')).toHaveCount(0); // ya no hay borrador

    // Enviada, el proyecto sigue igual hasta que Control autorice.
    expect((await actividades()).find((a) => a.id === excavacion.id)!.cant_autorizada).toBeNull();
    expect(await trazos()).toBe(trazosAntes);

    // --- 2. Control la autoriza con efecto -----------------------------------------
    const control = await (await browser.newContext()).newPage();
    await entrarComo(control, 'control');
    await control.goto('/solicitudes-cambio');
    const fila = control.getByRole('row', { name: new RegExp(`${clave}.*excavación que el catálogo no contó`) });
    await expect(fila).toBeVisible();
    await fila.getByRole('button', { name: 'Autorizar' }).click();
    const dialogo = control.getByRole('dialog', { name: 'Autorizar solicitud de cambio' });
    await dialogo.getByLabel('Impacto').fill('Sube el costo final; lo paga la empresa');
    await dialogo.getByLabel('Orden de cambio').fill('OC-E2E-PLANO-1');
    await dialogo.getByRole('button', { name: 'Autorizar', exact: true }).click();
    await expect(control.getByRole('status').first()).toContainText('autorizada');

    const despues = (await actividades()).find((a) => a.id === excavacion.id)!;
    expect(Number(despues.cant_base)).toBe(Number(excavacion.cant_base));
    expect(Number(despues.cant_autorizada)).toBeCloseTo(total, 4);
    // Autorizar tampoco crea trazos: lo medido sigue siendo lo medido.
    expect(await trazos()).toBe(trazosAntes);

    // --- 3. Control de obra no ve la pestaña ---------------------------------------
    await control.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    await expect(control.getByRole('tab', { name: 'Planos' })).toBeVisible();
    await expect(control.getByRole('tab', { name: 'Solicitud' })).toHaveCount(0);
  });
});
