import { entrarComo, expect, llamarApi, solicitarApi, test } from '../infraestructura';

/**
 * Solicitud de cambio (SOV de obra) con líneas tecleadas: solicitar -> autorizar
 * con efecto -> rechazar (fase S1, D-557 a D-559, D-660).
 *
 *  1. El **residente** arma una solicitud con dos líneas —más cantidad de una
 *     actividad y un trabajo fuera de catálogo, con descripción y sin clave— y la
 *     envía. Nada cambia en la obra todavía.
 *  2. **Control de obra** la ve en su bandeja con el detalle por línea. Autorizar
 *     pide causa, impacto y orden de cambio. Al autorizar se aplica el efecto de
 *     siempre: sube el techo autorizado de la actividad (`cant_base` NO se toca) y
 *     se da de alta el trabajo fuera de catálogo; `/controles-cambio` ve los
 *     controles que nacieron de ella.
 *  3. Otra solicitud se **rechaza** con su motivo: el residente lo lee y la obra no
 *     cambia.
 *  4. El residente no resuelve, ni lo suyo.
 *
 * Es una obra nueva por corrida: no consume obras de la semilla.
 */

test.describe('Solicitud de cambio · solicitar, autorizar con efecto y rechazar', () => {
  test.setTimeout(120_000);

  test('el residente pide, Control autoriza con efecto o rechaza con rastro', async ({ browser, request }) => {
    const clave = `SOL-${Date.now().toString(36).toUpperCase()}`;

    // --- Una obra nueva con sus actividades (E2E-EXC y E2E-PLA, base 100 y 80) ------
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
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
    const excavacion = (await actividades()).find((a) => a.concepto_clave === 'E2E-EXC')!;
    expect(Number(excavacion.cant_base)).toBe(100);
    const antes = (await actividades()).length;

    // --- 1. El residente arma la solicitud ------------------------------------
    const residente = await (await browser.newContext()).newPage();
    await entrarComo(residente, 'residente');
    await residente.goto('/solicitudes-cambio');
    await expect(residente.getByRole('heading', { name: 'Solicitud de cambio' })).toBeVisible();
    // El residente solicita y no resuelve: no hay botones de autorizar.
    await expect(residente.getByRole('button', { name: 'Autorizar' })).toHaveCount(0);

    await residente.getByRole('button', { name: 'Nueva solicitud' }).click();
    const captura = residente.getByRole('dialog', { name: 'Nueva solicitud de cambio' });
    await captura.getByLabel('Obra', { exact: true }).selectOption({ label: clave });
    await captura.getByLabel('Por qué hace falta').fill('Faltó el eje 3 y apareció un muro que el proyecto no traía');
    await captura.getByLabel('Causa (opcional)').selectOption('omision_de_proyecto');

    // Línea 1: más cantidad de una actividad que ya está (el techo actual es 120).
    const botonEnviar = captura.getByRole('button', { name: 'Enviar a Control de obra' });
    await expect(botonEnviar).toBeDisabled();
    const selectorActividad = captura.getByLabel('Actividad', { exact: true });
    await expect(selectorActividad.locator('option', { hasText: 'E2E-EXC' })).toHaveCount(1);
    await selectorActividad.selectOption(
      (await selectorActividad.locator('option', { hasText: 'E2E-EXC' }).getAttribute('value'))!,
    );
    await captura.getByLabel('Cantidad total que necesitas').fill('150');
    await captura.getByLabel('Por qué esta línea').fill('Falta el eje 3');
    await expect(botonEnviar).toBeEnabled();

    // Línea 2: fuera de catálogo, con descripción y unidad; sin clave ni precio.
    await captura.getByRole('button', { name: 'Agregar línea' }).click();
    const linea2 = captura.getByRole('group', { name: 'Línea 2' });
    await linea2.getByLabel(/Línea 2: qué se pide/).selectOption('fuera_catalogo');
    await expect(botonEnviar).toBeDisabled(); // la línea 2 está incompleta
    await linea2.getByLabel('Descripción del trabajo').fill('Demoler muro que el proyecto no traía');
    await linea2.getByLabel('Cantidad').fill('12.5');
    const unidades = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/unidades');
    await linea2.getByLabel('Unidad').selectOption(unidades.find((u) => u.clave === 'm2')!.id);
    await linea2.getByLabel('Por qué esta línea').fill('Apareció al descubrir');
    await expect(botonEnviar).toBeEnabled();
    await botonEnviar.click();

    await expect(residente.getByRole('status').first()).toContainText('Solicitud enviada');
    await expect(residente.getByRole('row', { name: new RegExp(`^.*${clave}.*Faltó el eje 3`) })).toBeVisible();

    // Nada cambió en la obra todavía.
    expect((await actividades()).length).toBe(antes);
    const sinCambio = (await actividades()).find((a) => a.id === excavacion.id)!;
    expect(sinCambio.cant_autorizada).toBeNull();
    expect(await llamarApi<unknown[]>(request, 'control', 'GET', `/controles-cambio?obra_id=${obra.id}`)).toHaveLength(0);

    // --- 2. Control la ve, con el detalle por línea, y la autoriza -------------
    const control = await (await browser.newContext()).newPage();
    await entrarComo(control, 'control');
    await control.goto('/solicitudes-cambio');
    const fila = control.getByRole('row', { name: new RegExp(`${clave}.*Faltó el eje 3`) });
    await expect(fila).toBeVisible();
    await expect(fila).toContainText('Omisión de proyecto');
    await fila.getByRole('button', { name: /^Líneas de/ }).click();
    const detalle = control.getByTestId('linea-de-solicitud');
    await expect(detalle).toHaveCount(2);
    await expect(detalle.first()).toContainText('Falta el eje 3');
    await expect(control.getByText('Demoler muro que el proyecto no traía').first()).toBeVisible();

    await fila.getByRole('button', { name: 'Autorizar' }).click();
    const dialogo = control.getByRole('dialog', { name: 'Autorizar solicitud de cambio' });
    const confirmar = dialogo.getByRole('button', { name: 'Autorizar', exact: true });
    // Causa, impacto y orden de cambio: sin ellos no se puede.
    await expect(dialogo.getByLabel('Causa')).toHaveValue('omision_de_proyecto'); // la que propuso el residente
    await expect(confirmar).toBeDisabled();
    await dialogo.getByLabel('Impacto').fill('Sube el costo final; lo paga la empresa');
    await expect(confirmar).toBeDisabled();
    await dialogo.getByLabel('Orden de cambio').fill('OC-E2E-SOL-1');
    // Lo fuera de catálogo no tiene precio: lo fija Control al autorizar la línea (el estimado del residente es referencia).
    await expect(confirmar).toBeDisabled();
    await dialogo.getByLabel(/^Precio de la línea 2/).fill('410');
    await expect(confirmar).toBeEnabled();
    await confirmar.click();
    await expect(control.getByRole('status').first()).toContainText('autorizada');
    await expect(control.getByRole('row', { name: new RegExp(`${clave}.*Faltó el eje 3`) })).toHaveCount(0); // ya no está por resolver

    // El efecto de siempre: sube el techo, NO la base, y se da de alta lo fuera de catálogo.
    const despues = await actividades();
    const subida = despues.find((a) => a.id === excavacion.id)!;
    expect(Number(subida.cant_base)).toBe(100);
    expect(Number(subida.cant_autorizada)).toBe(150);
    const nueva = despues.find((a) => a.extra && a.descripcion === 'Demoler muro que el proyecto no traía');
    expect(nueva, 'el trabajo fuera de catálogo se dio de alta al autorizar').toBeDefined();
    expect(Number(nueva!.precio_destajo), 'con el precio que fijó Control').toBe(410);
    expect(despues.length).toBe(antes + 1);

    // `/controles-cambio` ve los controles que nacieron de ella, ya autorizados con la misma orden.
    const controles = await llamarApi<{ tipo: string; estatus: string; orden_cambio: string | null }[]>(
      request,
      'control',
      'GET',
      `/controles-cambio?obra_id=${obra.id}`,
    );
    expect(controles.map((c) => c.tipo).sort()).toEqual(['extra_catalogo', 'fuera_catalogo']);
    expect(controles.every((c) => c.estatus === 'autorizado' && c.orden_cambio === 'OC-E2E-SOL-1')).toBe(true);

    // La solicitud guarda causa, impacto y orden; el residente la ve autorizada.
    await residente.goto('/solicitudes-cambio');
    await residente.getByRole('tab', { name: 'Autorizadas' }).click();
    const autorizada = residente.getByRole('row', { name: new RegExp(`${clave}.*Faltó el eje 3`) });
    await expect(autorizada).toContainText('Autorizada');
    await expect(autorizada).toContainText('OC-E2E-SOL-1');

    // --- 3. Otra solicitud: Control la rechaza con su motivo ------------------
    const segunda = await solicitarApi(request, 'residente', 'POST', `/obras/${obra.id}/solicitudes-cambio`, {
      motivo: 'Quiero más plantilla por si acaso',
      lineas: [
        {
          tipo: 'extra_catalogo',
          actividad_id: (despues.find((a) => a.concepto_clave === 'E2E-PLA'))!.id,
          cantidad: '200',
          justificacion: 'Por si acaso',
        },
      ],
    });
    expect(segunda.status()).toBe(201);

    // El residente no resuelve, ni lo suyo.
    const intento = await solicitarApi(
      request,
      'residente',
      'POST',
      `/solicitudes-cambio/${(await segunda.json()).id}/resolver`,
      { autorizada: false, nota: 'yo mismo' },
    );
    expect(intento.status()).toBe(403);

    await control.goto('/solicitudes-cambio');
    const filaSegunda = control.getByRole('row', { name: new RegExp(`${clave}.*Quiero más plantilla`) });
    await filaSegunda.getByRole('button', { name: 'Rechazar' }).click();
    const rechazo = control.getByRole('dialog', { name: 'Rechazar solicitud de cambio' });
    await expect(rechazo.getByRole('button', { name: 'Rechazar', exact: true })).toBeDisabled(); // sin motivo no se rechaza
    await rechazo.getByLabel('Por qué se rechaza').fill('Ya estaba en el alcance del contrato');
    await rechazo.getByRole('button', { name: 'Rechazar', exact: true }).click();
    await expect(control.getByRole('status').first()).toContainText('rechazada');

    // El residente lee el motivo; la obra no cambió.
    await residente.goto('/solicitudes-cambio');
    await residente.getByRole('tab', { name: 'Rechazadas' }).click();
    const filaRechazada = residente.getByRole('row', { name: new RegExp(`${clave}.*Quiero más plantilla`) });
    await expect(filaRechazada).toContainText('Rechazada');
    await filaRechazada.getByRole('button', { name: /^Líneas de/ }).click();
    await expect(residente.getByText('Ya estaba en el alcance del contrato')).toBeVisible();

    const final = await actividades();
    expect(Number(final.find((a) => a.concepto_clave === 'E2E-PLA')!.cant_base)).toBe(80);
    expect(final.find((a) => a.concepto_clave === 'E2E-PLA')!.cant_autorizada).toBeNull();
    expect(final.length).toBe(antes + 1);
    expect(await llamarApi<unknown[]>(request, 'control', 'GET', `/controles-cambio?obra_id=${obra.id}`)).toHaveLength(2);
  });
});
