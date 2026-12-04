import { entrarComo, expect, hayRoles, llamarApi, motivoSinRoles, solicitarApi, test } from '../infraestructura';

/**
 * La instalación de gas (SAL-GAS, REC-GAS): la salida de cada aparato (un punto del plano) toma sus conceptos del catálogo vigente y el recorrido de tubería (una línea con diámetro) solo
 * cuenta el exceso sobre el tubo que ya trae cada salida conectada.
 *
 *  1. La biblioteca trae Instalación de gas; la tarjeta de la salida calcula con el aparato, la ranura y el equipo; la del recorrido muestra la resta del tubo de las salidas y el exceso
 *     (instalación tipo: estufa 12 m + boiler 8 m de PE-AL-PE de 3/8″ en su APU; 10 m medidos no suman y 30 m medidos − 20 m = 10 ml). Costos propone el concepto nuevo (EJ-880) y no puede
 *     autorizarlo.
 *  2. En la zona: tres salidas y un recorrido de 40 m conectado a ellas dan 8 ml de exceso; se cambia la subida a Planta Alta, se desconecta una salida (su tubo vuelve al exceso), se asigna a
 *     un espacio (el concepto propuesto no cuenta en ninguna partida) y se quita. Un punto o una línea mide una sola instalación y una salida alimenta un solo recorrido.
 *  3. Costos lee la instalación sin poder editarla.
 *
 * Las instalaciones se crean por la API (el punto y la línea del plano se eligen en el visor, que otros specs ya cubren); el spec no crea castillos: el rango 26.0 de `altoPropio` queda
 * reservado para él por si lo hiciera (infraestructura.ts).
 */

const ROLES_G = ['control', 'costos'] as const;

async function prepararInstalacion(request: Parameters<typeof llamarApi>[0], prefijo: string) {
  const sufijo = `${Date.now().toString(36)}${Math.floor(Math.random() * 1296).toString(36)}`.toUpperCase(); // único aun con varias repeticiones en el mismo milisegundo
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    clave: `${prefijo}-${sufijo}`,
  });
  const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Instalación de gas', archivo_url: 'planos/gas.dwg' });
  const nombre = `Cocina ${sufijo}`;
  const zona = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre, altura_libre_m: '0.50', espesor_m: '0.14' });
  const trazo = async (wkt: string) =>
    (await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: wkt, enlaces: [] })).trazo_id;
  const estufa = await trazo('POINT(1 1)');
  const boiler = await trazo('POINT(2 1)');
  const asador = await trazo('POINT(3 1)');
  const linea = await trazo('LINESTRING(0 2, 40 2)'); // 40 unidades de plano = 40 m con la escala sin calibrar
  const otra = await trazo('LINESTRING(0 5, 6 5)');
  const url = `/zonas-de-losa/${zona.id}/instalaciones-de-gas`;
  const salida = (trazo_id: string, aparato: string) => llamarApi<{ id: string }>(request, 'control', 'POST', url, { elemento_clave: 'SAL-GAS', trazo_id, aparato });
  const s1 = await salida(estufa, 'estufa'); // 12 m de tubo en su APU (IGAS-01030: 0.12 rollo de 100 m)
  const s2 = await salida(boiler, 'boiler'); // 8 m (IGAS-01010: 0.08 rollo)
  const s3 = await salida(asador, 'asador'); // 12 m (IGAS-01141: 0.48 rollo de 25 m)
  return { obra, actividad: actividad!, plano, zona, nombre, linea, otra, url, salidas: [s1.id, s2.id, s3.id] };
}

type Instalacion = { id: string; elemento_clave: string; diametro: string | null; subida_m: number; espacio_id: string | null; salidas_conectadas: string[] };

test.describe('Cuantificador · instalación de gas', () => {
  test.skip(!hayRoles(...ROLES_G), motivoSinRoles(...ROLES_G));
  test.setTimeout(240_000);

  test('la biblioteca trae la salida y el recorrido; el recorrido resta el tubo de las salidas y Costos propone el concepto', async ({ page, request }) => {
    const { obra, plano } = await prepararInstalacion(request, 'GB');
    await page.setViewportSize({ width: 1400, height: 1100 });
    await entrarComo(page, 'costos');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Elementos/ }).click();
    const biblioteca = page.getByRole('tabpanel', { name: /Elementos/ }).getByRole('navigation', { name: 'Biblioteca de elementos' });
    await biblioteca.getByRole('button', { name: 'Expandir todo' }).click();
    await expect(biblioteca.getByRole('button', { name: /Instalación de gas/ })).toBeVisible();

    // La salida: conceptos del catálogo vigente del aparato, cada uno en su etapa; la caja de válvulas solo trae su ranura.
    await biblioteca.getByRole('button', { name: /^SAL-GAS\b/ }).click();
    const area = page.getByRole('region', { name: 'Elementos', exact: true });
    const salida = area.getByRole('article', { name: /SAL-GAS/ });
    await expect(salida.getByTestId('salida-tubo')).toContainText('Ya incluye 12.00 m de tubo');
    await expect(salida.locator('[data-conceptos-de-la-instalacion] [data-concepto]')).toHaveCount(2);
    await expect(salida.locator('[data-concepto="IGAS-01030"]')).toContainText('Salida (CIM)');
    await expect(salida.locator('[data-concepto="IGAS-02030"]')).toContainText('Ranura y conexión en muro');
    await salida.getByLabel('Equipo').check();
    await expect(salida.locator('[data-concepto="EQU-02010"]')).toBeVisible();
    await salida.getByLabel('Aparato de la salida').selectOption('recamara');
    await expect(salida.locator('[data-concepto="IGAS-01110"]')).toBeVisible();
    await salida.getByLabel('Variante de la salida').selectOption('IGAS-01111');
    await expect(salida.locator('[data-concepto="IGAS-01111"]')).toBeVisible();
    await expect(salida.getByTestId('salida-tubo')).toContainText('Ya incluye 10.00 m de tubo');
    await salida.getByLabel('Aparato de la salida').selectOption('caja_de_valvulas');
    await expect(salida.locator('[data-concepto="IGAS-02130"]')).toBeVisible();
    await expect(salida.locator('[data-conceptos-de-la-instalacion] [data-concepto]')).toHaveCount(1);
    await expect(salida.getByLabel('Ranura y conexión en muro')).toBeDisabled();

    // El recorrido de la instalación tipo: estufa 12 m + boiler 8 m = 20 m que ya traen sus APU.
    await biblioteca.getByRole('button', { name: /^REC-GAS\b/ }).click();
    const recorrido = area.getByRole('article', { name: /REC-GAS/ });
    for (const aparato of ['estufa', 'boiler']) {
      await recorrido.getByLabel('Aparato de la salida que alimenta').selectOption(aparato);
      await recorrido.getByRole('button', { name: 'Agregar una salida que alimenta' }).click();
    }
    await expect(recorrido.getByTestId('recorrido-resta')).toContainText('20.00 m (estufa 12.00 m + boiler 8.00 m)');
    // 10 m medidos no pasan del tubo de las salidas: no suma.
    await expect(recorrido.getByTestId('recorrido-exceso')).toContainText('exceso 0.00 ml');
    await expect(recorrido.getByTestId('recorrido-exceso')).toContainText('no suma');
    await recorrido.getByLabel('Largo del recorrido en metros').fill('30');
    await expect(recorrido.getByTestId('recorrido-exceso')).toContainText('exceso 10.00 ml');
    await expect(recorrido.locator('[data-concepto="EJ-880"]')).toContainText('10.00 ml');
    await expect(recorrido.getByTestId('instalacion-mano-de-obra')).toContainText('no calcula mano de obra');

    // Costos propone el concepto (clave provisional, sin precio) y no puede autorizarlo. El ciclo es idempotente: solo se pulsa el botón si falta.
    const vigentes = async () =>
      (await llamarApi<{ concepto_clave: string; estado: string }[]>(request, 'control', 'GET', '/biblioteca-de-elementos/instalacion-de-gas/REC-GAS/propuestas')).filter(
        (x) => x.estado !== 'rechazada',
      );
    if ((await vigentes()).length < 1) {
      await recorrido.getByRole('button', { name: 'Proponer el concepto de tubería de gas' }).click();
      await expect.poll(async () => (await vigentes()).length).toBeGreaterThanOrEqual(1);
    }
    await page.reload();
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Elementos/ }).click();
    const biblioteca2 = page.getByRole('tabpanel', { name: /Elementos/ }).getByRole('navigation', { name: 'Biblioteca de elementos' });
    await biblioteca2.getByRole('button', { name: 'Expandir todo' }).click();
    await biblioteca2.getByRole('button', { name: /^REC-GAS\b/ }).click();
    const recorrido2 = page.getByRole('region', { name: 'Elementos', exact: true }).getByRole('article', { name: /REC-GAS/ });
    await expect(recorrido2.locator('[data-concepto-propuesto="EJ-880"]')).toHaveAttribute('data-estado-propuesta', /^(pendiente|autorizada)$/);
    await expect(recorrido2.getByRole('button', { name: 'Autorizar' })).toHaveCount(0); // Costos no autoriza
    await expect(recorrido2.getByText('G2')).toBeVisible();
  });

  test('Control de obra: la zona suma el exceso del recorrido, cambia la subida, desconecta una salida, no repite trazo ni conexión, se asigna a un espacio y se quita', async ({ page, request }) => {
    const { obra, actividad, plano, zona, nombre, linea, otra, url, salidas } = await prepararInstalacion(request, 'GD');
    const rec = await llamarApi<{ id: string }>(request, 'control', 'POST', url, { elemento_clave: 'REC-GAS', trazo_id: linea, diametro: '3/8', salidas_conectadas: salidas });
    const lista = async () => llamarApi<Instalacion[]>(request, 'control', 'GET', url);

    await page.setViewportSize({ width: 1280, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad.id}`);
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaEl = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaEl.getByRole('button', { name: `Instalación de gas de ${nombre}` }).click();
    const panel = zonaEl.getByTestId('instalaciones-de-gas-de-la-zona');
    await expect(panel.locator('[data-instalacion-de-gas-de-la-zona]')).toHaveCount(4);
    // 40 m de línea − (12 + 8 + 12) m que ya traen la estufa, el boiler y el asador = 8 ml de exceso.
    await expect(panel.getByTestId('recorrido-de-gas-resumen')).toContainText('Medido 40.00 m (40.00 de la línea + 0.00 de subida) − tubo de 3 salidas conectadas 32.00 m = exceso 8.00 ml');
    await expect(panel.getByTestId('instalaciones-de-gas-resumen')).toContainText('3 salidas · 1 recorridos · medido 40.00 m − tubo de las salidas 32.00 m = exceso 8.00 m');
    await expect(panel.getByTestId('instalaciones-de-gas-resumen')).toContainText('IGAS-01030 1.00 sal');
    await expect(panel.getByTestId('instalaciones-de-gas-resumen')).toContainText('EJ-880 8.00 ml');

    // 2.8 m de subida a la azotea: 42.8 m medidos − 32 = 10.8 ml.
    const recorrido = panel.locator(`[data-instalacion-de-gas-de-la-zona="${rec.id}"]`);
    await recorrido.getByLabel('Subida de Recorrido de gas 4').fill('2.8');
    await recorrido.getByRole('button', { name: 'Guardar Recorrido de gas 4' }).click();
    await expect(panel.getByTestId('recorrido-de-gas-resumen')).toContainText('Medido 42.80 m (40.00 de la línea + 2.80 de subida)');
    await expect(panel.getByTestId('recorrido-de-gas-resumen')).toContainText('exceso 10.80 ml');
    await expect(panel.getByTestId('instalaciones-de-gas-resumen')).toContainText('EJ-880 10.80 ml');
    expect((await lista()).find((x) => x.id === rec.id)).toMatchObject({ diametro: '3/8', subida_m: 2.8 });

    // Desconectar el asador (12 m): su tubo vuelve al exceso (42.8 − 20 = 22.8 ml).
    await recorrido.getByLabel(new RegExp(`Conectar asador ${salidas[2]!.slice(0, 4)} a Recorrido de gas 4`)).uncheck();
    await recorrido.getByRole('button', { name: 'Guardar Recorrido de gas 4' }).click();
    await expect(panel.getByTestId('recorrido-de-gas-resumen')).toContainText('exceso 22.80 ml');
    await expect.poll(async () => (await lista()).find((x) => x.id === rec.id)?.salidas_conectadas.length).toBe(2);

    // Un trazo mide una sola instalación y una salida alimenta un solo recorrido (422).
    const repetido = await solicitarApi(request, 'control', 'POST', url, { elemento_clave: 'SAL-GAS', trazo_id: linea, aparato: 'estufa' });
    expect(repetido.status()).toBe(422);
    expect(await repetido.text()).toContain('ya mide otra');
    const doble = await solicitarApi(request, 'control', 'POST', url, { elemento_clave: 'REC-GAS', trazo_id: otra, salidas_conectadas: [salidas[0]] });
    expect(doble.status()).toBe(422);
    expect(await doble.text()).toContain('otro recorrido');
    expect(await lista()).toHaveLength(4);

    // Asignar el recorrido a un espacio: su concepto sigue siendo una propuesta y no cuenta en ninguna partida.
    const espacio = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/espacios`, { nombre: 'Cocina norte', tipo: 'otro' });
    await page.reload();
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaFinal = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaFinal.getByRole('button', { name: `Instalación de gas de ${nombre}` }).click();
    const panel2 = zonaFinal.getByTestId('instalaciones-de-gas-de-la-zona');
    await panel2.getByLabel('Espacio de Recorrido de gas 4').selectOption(espacio.id);
    await expect.poll(async () => (await lista()).find((x) => x.id === rec.id)?.espacio_id).toBe(espacio.id);
    const filas = panel2.getByRole('table', { name: 'Lo que paga la instalación de gas de cada espacio' }).locator('tr[data-espacio="Cocina norte"][data-concepto="EJ-880"]');
    await expect(filas).toHaveCount(1);
    await expect(filas).toHaveAttribute('data-estado-de-partida', 'propuesto');

    // El concepto propuesto se ve en el recorrido (el ciclo es idempotente: se propone por la API si falta) y se quitan las instalaciones.
    await llamarApi(request, 'control', 'POST', '/biblioteca-de-elementos/instalacion-de-gas/REC-GAS/propuestas/concepto');
    await page.reload();
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaConConcepto = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaConConcepto.getByRole('button', { name: `Instalación de gas de ${nombre}` }).click();
    const panel3 = zonaConConcepto.getByTestId('instalaciones-de-gas-de-la-zona');
    await expect(panel3.locator(`[data-instalacion-de-gas-de-la-zona="${rec.id}"]`).getByText(/EJ-880 · (autorizado|propuesto, pendiente)/)).toBeVisible();
    await panel3.getByRole('button', { name: 'Quitar Recorrido de gas 4' }).click();
    await expect(panel3.locator('[data-instalacion-de-gas-de-la-zona]')).toHaveCount(3);
    await expect.poll(async () => (await lista()).length).toBe(3);
    // Quitar una salida deja a las demás con lo suyo.
    await panel3.getByRole('button', { name: 'Quitar Salida de gas 1' }).click();
    await expect.poll(async () => (await lista()).length).toBe(2);
    void zona;
  });

  test('Costos lee la instalación sin editarla y solo puede proponer el concepto', async ({ page, request }) => {
    const { obra, actividad, plano, nombre, linea, url, salidas } = await prepararInstalacion(request, 'GE');
    await llamarApi(request, 'control', 'POST', url, { elemento_clave: 'REC-GAS', trazo_id: linea, salidas_conectadas: salidas });
    await page.setViewportSize({ width: 1280, height: 1000 });
    // Costos puede proponer, y lo prueba su propia llamada a la API (idempotente por clave: crea lo que falte o reconoce lo ya propuesto; un 403 la haría fallar).
    // Las propuestas son de toda la organización y otros specs en paralelo las crean a su ritmo; dejarlas ya propuestas ANTES de abrir la página fija el
    // estado que se observa (sin botón de proponer) en lugar de depender del orden en que corrió cada spec.
    const propuesta = await solicitarApi(request, 'costos', 'POST', '/biblioteca-de-elementos/instalacion-de-gas/REC-GAS/propuestas/concepto');
    expect(propuesta.ok(), `Costos propone: ${propuesta.status()} ${await propuesta.text()}`).toBeTruthy();
    await entrarComo(page, 'costos');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad.id}`);
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaEl = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaEl.getByRole('button', { name: `Instalación de gas de ${nombre}` }).click();
    const panel = zonaEl.getByTestId('instalaciones-de-gas-de-la-zona');
    await expect(panel.locator('[data-instalacion-de-gas-de-la-zona]')).toHaveCount(4);
    await expect(panel.getByLabel('Aparato de Salida de gas 1')).toBeDisabled();
    await expect(panel.getByLabel('Diámetro de Recorrido de gas 4')).toBeDisabled();
    await expect(panel.getByLabel('Espacio de Salida de gas 1')).toBeDisabled();
    await expect(panel.getByRole('button', { name: /^Quitar / })).toHaveCount(0);
    await expect(panel.getByRole('button', { name: /^Guardar / })).toHaveCount(0);
    // Resumen (siempre presente) y botón (solo si falta proponer) son cosas distintas: se afirman por separado, ya sin depender de lo que otro spec haya propuesto.
    await expect(panel.getByTestId('instalaciones-de-gas-resumen')).toBeVisible();
    await expect(panel.getByRole('button', { name: 'Proponer el concepto de tubería de gas' })).toHaveCount(0);
  });
});
