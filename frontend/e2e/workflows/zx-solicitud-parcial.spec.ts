import { entrarComo, expect, llamarApi, solicitarApi, test } from '../infraestructura';

/**
 * Solicitud de cambio con autorización parcial por línea (fase S2.5, D-660).
 *
 *  1. El **residente** envía una solicitud de tres líneas: más cantidad de dos actividades y un
 *     trabajo fuera de catálogo (con descripción, sin clave y sin precio de catálogo).
 *  2. **Control de obra** decide cada línea: autoriza la primera, fija **el precio** del trabajo
 *     fuera de catálogo al autorizarlo (sin él no se puede) y **rechaza la tercera con su motivo**
 *     (sin él tampoco). La solicitud queda `parcial`.
 *  3. Solo lo autorizado abre control de cambio y se aplica: sube el techo de la primera (la base
 *     NO se toca), se da de alta lo fuera de catálogo con el precio de Control; lo rechazado no
 *     tiene efecto en la obra.
 *  4. El residente ve el estatus de cada línea, el motivo del rechazo y el precio que fijó Control.
 *
 * Es una obra nueva por corrida.
 */

test.describe('Solicitud de cambio · autorización parcial por línea', () => {
  test.setTimeout(120_000);

  test('Control autoriza unas líneas y rechaza otras; solo lo autorizado se aplica', async ({ browser, request }) => {
    const clave = `PAR-${Date.now().toString(36).toUpperCase()}`;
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
    type Actividad = {
      id: string;
      concepto_clave: string | null;
      descripcion: string | null;
      cant_base: string;
      cant_autorizada: string | null;
      precio_destajo: string | null;
      extra: boolean;
    };
    const actividades = () => llamarApi<Actividad[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    const inicial = await actividades();
    const excavacion = inicial.find((a) => a.concepto_clave === 'E2E-EXC')!;
    const plantilla = inicial.find((a) => a.concepto_clave === 'E2E-PLA')!;

    // --- 1. El residente envía tres líneas ---------------------------------------------
    const pedida = await solicitarApi(request, 'residente', 'POST', `/obras/${obra.id}/solicitudes-cambio`, {
      motivo: 'Cambios de la semana en la obra',
      causa_propuesta: 'omision_de_proyecto',
      lineas: [
        { tipo: 'extra_catalogo', actividad_id: excavacion.id, cantidad: '150', justificacion: 'Falta el eje 3' },
        {
          tipo: 'fuera_catalogo',
          descripcion: 'Demoler muro que el proyecto no traía',
          unidad_id: unidades.find((u) => u.clave === 'm2')!.id,
          cantidad: '12.5',
          justificacion: 'Apareció al descubrir',
        },
        { tipo: 'extra_catalogo', actividad_id: plantilla.id, cantidad: '200', justificacion: 'Por si acaso' },
      ],
    });
    expect(pedida.status()).toBe(201);
    const solicitudId = (await pedida.json()).id as string;

    // --- 2. Control decide cada línea ----------------------------------------------------
    const control = await (await browser.newContext()).newPage();
    await entrarComo(control, 'control');
    await control.goto('/solicitudes-cambio');
    const fila = control.getByRole('row', { name: new RegExp(`${clave}.*Cambios de la semana`) });
    await fila.getByRole('button', { name: 'Autorizar' }).click();
    const dialogo = control.getByRole('dialog', { name: 'Autorizar solicitud de cambio' });
    const confirmar = dialogo.getByRole('button', { name: /^Autorizar/ });
    await expect(dialogo.getByLabel(/^Decisión de la línea \d/)).toHaveCount(3);

    await dialogo.getByLabel('Impacto').fill('Sube el costo final; lo paga la empresa');
    await dialogo.getByLabel('Orden de cambio').fill('OC-E2E-PAR-1');
    // Autorizar todo sin el precio de lo fuera de catálogo no se puede.
    await expect(confirmar).toBeDisabled();
    await dialogo.getByLabel(/^Precio de la línea 2/).fill('410');
    await expect(confirmar).toBeEnabled();
    await expect(confirmar).toHaveText('Autorizar');

    // Rechazar la tercera pide su motivo, y la solicitud va a quedar parcial.
    await dialogo.getByLabel('Decisión de la línea 3').selectOption('rechazar');
    await expect(confirmar).toBeDisabled();
    await dialogo.getByLabel(/^Motivo del rechazo de la línea 3/).fill('Ya viene en el alcance del contrato');
    await expect(confirmar).toBeEnabled();
    await expect(confirmar).toHaveText('Autorizar parcialmente');
    await expect(dialogo.getByRole('status')).toContainText('parcial');
    await confirmar.click();
    await expect(control.getByRole('status').first()).toContainText('parcial');

    // Ya no está por resolver: está en «Parciales», con el conteo de cada lado.
    await expect(control.getByRole('row', { name: new RegExp(`${clave}.*Cambios de la semana`) })).toHaveCount(0);
    await control.getByRole('tab', { name: 'Parciales' }).click();
    const parcial = control.getByRole('row', { name: new RegExp(`${clave}.*Cambios de la semana`) });
    await expect(parcial).toContainText('Parcial');
    await expect(parcial).toContainText('2 aut. · 1 rech.');
    await expect(parcial).toContainText('OC-E2E-PAR-1');

    // --- 3. Solo lo autorizado se aplicó -------------------------------------------------
    const despues = await actividades();
    const subida = despues.find((a) => a.id === excavacion.id)!;
    expect(Number(subida.cant_base)).toBe(100); // la base nunca se toca
    expect(Number(subida.cant_autorizada)).toBe(150);
    const intacta = despues.find((a) => a.id === plantilla.id)!;
    expect(Number(intacta.cant_base)).toBe(80);
    expect(intacta.cant_autorizada, 'lo rechazado no tiene efecto').toBeNull();
    const nuevas = despues.filter((a) => a.extra);
    expect(nuevas.map((a) => a.descripcion)).toEqual(['Demoler muro que el proyecto no traía']);
    expect(Number(nuevas[0]!.precio_destajo), 'el precio lo fijó Control').toBe(410);
    const controles = await llamarApi<{ tipo: string; orden_cambio: string | null }[]>(
      request, 'control', 'GET', `/controles-cambio?obra_id=${obra.id}`,
    );
    expect(controles.map((c) => c.tipo).sort()).toEqual(['extra_catalogo', 'fuera_catalogo']);
    expect(controles.every((c) => c.orden_cambio === 'OC-E2E-PAR-1')).toBe(true);

    // Una solicitud ya resuelta no se resuelve dos veces.
    const otra = await solicitarApi(request, 'control', 'POST', `/solicitudes-cambio/${solicitudId}/resolver`, {
      autorizada: false, nota: 'otra vez',
    });
    expect(otra.status()).toBe(404);

    // --- 4. El residente ve cada línea y el motivo del rechazo ----------------------------
    const residente = await (await browser.newContext()).newPage();
    await entrarComo(residente, 'residente');
    await residente.goto('/solicitudes-cambio');
    await expect(residente.getByRole('button', { name: 'Autorizar' })).toHaveCount(0);
    await residente.getByRole('tab', { name: 'Parciales' }).click();
    const suya = residente.getByRole('row', { name: new RegExp(`${clave}.*Cambios de la semana`) });
    await expect(suya).toContainText('Parcial');
    await suya.getByRole('button', { name: /^Líneas de/ }).click();
    const lineas = residente.getByTestId('linea-de-solicitud');
    await expect(lineas).toHaveCount(3);
    await expect(lineas.nth(0).getByTestId('estatus-de-linea')).toHaveText('Autorizada');
    await expect(lineas.nth(1).getByTestId('estatus-de-linea')).toHaveText('Autorizada');
    await expect(lineas.nth(1).getByTestId('precio-de-control')).toContainText('410');
    await expect(lineas.nth(2).getByTestId('estatus-de-linea')).toHaveText('Rechazada');
    await expect(lineas.nth(2).getByTestId('motivo-del-rechazo-de-linea')).toContainText(
      'Ya viene en el alcance del contrato',
    );

    // Y en su menú tiene el control de cambio, con la obra de cada uno y sin poder resolverlo.
    await residente.getByRole('link', { name: 'Control de cambio' }).click();
    await expect(residente.getByRole('row').filter({ hasText: clave })).toHaveCount(2);
    await expect(residente.getByRole('button', { name: 'Autorizar' })).toHaveCount(0);
  });
});
