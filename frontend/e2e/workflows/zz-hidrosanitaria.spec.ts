import { entrarComo, expect, hayRoles, llamarApi, motivoSinRoles, solicitarApi, test } from '../infraestructura';

/**
 * La instalación hidrosanitaria (SAL-HID, SAL-SAN, REC-HID, REC-SAN), hidráulica y sanitaria por separado: la salida de cada aparato (un punto del plano) toma sus conceptos del catálogo
 * vigente y el recorrido de tubería (una línea con diámetro) solo cuenta el exceso sobre el tubo que ya trae cada salida conectada.
 *
 *  1. La biblioteca trae Instalación hidráulica e Instalación sanitaria; la tarjeta de la salida calcula con el aparato, la ranura y el mueble; la del recorrido muestra la resta del tubo de
 *     las salidas y el exceso (baño tipo: WC 1 m + lavamanos 2 m + regadera 3 m de CPVC; 10 m medidos − 6 m = 4 ml). Costos propone los conceptos nuevos (EJ-870…) y no puede autorizarlos.
 *  2. En la zona: tres salidas y un recorrido de 10 m conectado a ellas dan 4 ml de exceso; se cambia el diámetro y la subida a Planta Alta, se desconecta una salida (su tubo vuelve al
 *     exceso), se asigna a un espacio (el concepto propuesto no cuenta en ninguna partida) y se quita. Un punto o una línea mide una sola instalación y una salida alimenta un solo recorrido.
 *  3. Costos lee la instalación sin poder editarla.
 *
 * Las instalaciones se crean por la API (el punto y la línea del plano se eligen en el visor, que otros specs ya cubren); el spec no crea castillos: el rango 24.0 de `altoPropio` queda
 * reservado para él por si lo hiciera (infraestructura.ts).
 */

const ROLES_H = ['control', 'costos'] as const;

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
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Instalación hidrosanitaria', archivo_url: 'planos/hidrosanitaria.dwg' });
  const nombre = `Baño ${sufijo}`;
  const zona = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre, altura_libre_m: '0.50', espesor_m: '0.14' });
  const trazo = async (wkt: string) =>
    (await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: wkt, enlaces: [] })).trazo_id;
  const wc = await trazo('POINT(1 1)');
  const lavamanos = await trazo('POINT(2 1)');
  const regadera = await trazo('POINT(3 1)');
  const linea = await trazo('LINESTRING(0 2, 10 2)'); // 10 unidades de plano = 10 m con la escala sin calibrar
  const otra = await trazo('LINESTRING(0 5, 6 5)');
  const url = `/zonas-de-losa/${zona.id}/instalaciones-hidrosanitarias`;
  const salida = (trazo_id: string, aparato: string) => llamarApi<{ id: string }>(request, 'control', 'POST', url, { elemento_clave: 'SAL-HID', trazo_id, aparato });
  const s1 = await salida(wc, 'wc');
  const s2 = await salida(lavamanos, 'lavamanos');
  const s3 = await salida(regadera, 'regadera');
  return { obra, actividad: actividad!, plano, zona, nombre, linea, otra, url, salidas: [s1.id, s2.id, s3.id] };
}

type Instalacion = { id: string; elemento_clave: string; diametro: string | null; subida_m: number; espacio_id: string | null; salidas_conectadas: string[] };

test.describe('Cuantificador · instalación hidrosanitaria', () => {
  test.skip(!hayRoles(...ROLES_H), motivoSinRoles(...ROLES_H));
  test.setTimeout(240_000);

  test('la biblioteca trae la salida y el recorrido; el recorrido resta el tubo de las salidas y Costos propone los conceptos', async ({ page, request }) => {
    const { obra, plano } = await prepararInstalacion(request, 'HB');
    await page.setViewportSize({ width: 1400, height: 1100 });
    await entrarComo(page, 'costos');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Elementos/ }).click();
    const biblioteca = page.getByRole('tabpanel', { name: /Elementos/ }).getByRole('navigation', { name: 'Biblioteca de elementos' });
    await biblioteca.getByRole('button', { name: 'Expandir todo' }).click();
    await expect(biblioteca.getByRole('button', { name: /Instalación hidráulica/ })).toBeVisible();
    await expect(biblioteca.getByRole('button', { name: /Instalación sanitaria/ })).toBeVisible();

    // La salida: conceptos del catálogo vigente del aparato, cada uno en su etapa; la regadera no trae ranura.
    await biblioteca.getByRole('button', { name: /^SAL-HID\b/ }).click();
    const area = page.getByRole('region', { name: 'Elementos', exact: true });
    const salida = area.getByRole('article', { name: /SAL-HID/ });
    await expect(salida.getByTestId('salida-tubo')).toContainText('Ya incluye 1.00 m de tubo');
    await expect(salida.locator('[data-conceptos-de-la-instalacion] [data-concepto]')).toHaveCount(2);
    await expect(salida.locator('[data-concepto="IHD-01040"]')).toContainText('Salida (CIM)');
    await expect(salida.locator('[data-concepto="IHD-02040"]')).toContainText('Ranura y conexión en muro');
    await salida.getByLabel('Mueble').check();
    await expect(salida.locator('[data-concepto="MSA-01010"]')).toBeVisible();
    await salida.getByLabel('Aparato de la salida').selectOption('regadera');
    await expect(salida.locator('[data-concepto="IHD-01050"]')).toBeVisible();
    await expect(salida.locator('[data-concepto="IHD-02050"]')).toHaveCount(0); // la ranura de la regadera está en revisión del catálogo: no se usa
    await expect(salida.getByLabel('Ranura y conexión en muro')).toBeDisabled();

    // El recorrido del baño tipo: 10 m medidos − (1 + 2 + 3) m que ya traen el WC, el lavamanos y la regadera = 4 ml de exceso.
    await biblioteca.getByRole('button', { name: /^REC-HID\b/ }).click();
    const recorrido = area.getByRole('article', { name: /REC-HID/ });
    for (const aparato of ['wc', 'lavamanos', 'regadera']) {
      await recorrido.getByLabel('Aparato de la salida que alimenta').selectOption(aparato);
      await recorrido.getByRole('button', { name: 'Agregar una salida que alimenta' }).click();
    }
    await expect(recorrido.getByTestId('recorrido-resta')).toContainText('6.00 m (wc 1.00 m + lavamanos 2.00 m + regadera 3.00 m)');
    await expect(recorrido.getByTestId('recorrido-exceso')).toContainText('exceso 4.00 ml');
    await expect(recorrido.locator('[data-concepto="EJ-870"]')).toContainText('4.00 ml');
    // Un recorrido más corto que el tubo de sus salidas no suma.
    await recorrido.getByLabel('Largo del recorrido en metros').fill('5');
    await expect(recorrido.getByTestId('recorrido-exceso')).toContainText('exceso 0.00 ml');
    await expect(recorrido.getByTestId('recorrido-exceso')).toContainText('no suma');
    await recorrido.getByLabel('Largo del recorrido en metros').fill('10');
    await recorrido.getByLabel('Diámetro del recorrido').selectOption('3/4');
    await expect(recorrido.locator('[data-concepto="EJ-871"]')).toContainText('4.00 ml');
    await expect(recorrido.getByTestId('instalacion-mano-de-obra')).toContainText('no calcula mano de obra');

    // Costos propone los conceptos (claves provisionales, sin precio) y no puede autorizarlos. El ciclo es idempotente: solo se pulsa el botón si falta.
    const vigentes = async () =>
      (await llamarApi<{ concepto_clave: string; estado: string }[]>(request, 'control', 'GET', '/biblioteca-de-elementos/instalacion-hidrosanitaria/REC-HID/propuestas')).filter(
        (x) => x.estado !== 'rechazada',
      );
    if ((await vigentes()).length < 3) {
      await recorrido.getByRole('button', { name: 'Proponer los conceptos de tubería' }).click();
      await expect.poll(async () => (await vigentes()).length).toBeGreaterThanOrEqual(3);
    }
    await page.reload();
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Elementos/ }).click();
    const biblioteca2 = page.getByRole('tabpanel', { name: /Elementos/ }).getByRole('navigation', { name: 'Biblioteca de elementos' });
    await biblioteca2.getByRole('button', { name: 'Expandir todo' }).click();
    await biblioteca2.getByRole('button', { name: /^REC-HID\b/ }).click();
    const recorrido2 = page.getByRole('region', { name: 'Elementos', exact: true }).getByRole('article', { name: /REC-HID/ });
    await expect(recorrido2.locator('[data-concepto-propuesto="EJ-870"]')).toHaveAttribute('data-estado-propuesta', /^(pendiente|autorizada)$/);
    await expect(recorrido2.getByRole('button', { name: 'Autorizar' })).toHaveCount(0); // Costos no autoriza
    await expect(recorrido2.getByText('H2')).toBeVisible();
  });

  test('Control de obra: la zona suma el exceso del recorrido, cambia diámetro y subida, desconecta una salida, no repite trazo ni conexión, se asigna a un espacio y se quita', async ({ page, request }) => {
    const { obra, actividad, plano, zona, nombre, linea, otra, url, salidas } = await prepararInstalacion(request, 'HD');
    const rec = await llamarApi<{ id: string }>(request, 'control', 'POST', url, { elemento_clave: 'REC-HID', trazo_id: linea, diametro: '1/2', salidas_conectadas: salidas });
    const lista = async () => llamarApi<Instalacion[]>(request, 'control', 'GET', url);

    await page.setViewportSize({ width: 1280, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad.id}`);
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaEl = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaEl.getByRole('button', { name: `Instalación hidrosanitaria de ${nombre}` }).click();
    const panel = zonaEl.getByTestId('instalaciones-hidrosanitarias-de-la-zona');
    await expect(panel.locator('[data-instalacion-de-la-zona]')).toHaveCount(4);
    await expect(panel.getByTestId('recorrido-resumen')).toContainText('Medido 10.00 m (10.00 de la línea + 0.00 de subida) − tubo de 3 salidas conectadas 6.00 m = exceso 4.00 ml');
    await expect(panel.getByTestId('instalaciones-resumen')).toContainText('3 salidas · 1 recorridos · medido 10.00 m − tubo de las salidas 6.00 m = exceso 4.00 m');
    await expect(panel.getByTestId('instalaciones-resumen')).toContainText('IHD-01040 1.00 sal');
    await expect(panel.getByTestId('instalaciones-resumen')).toContainText('EJ-870 4.00 ml');

    // Diámetro 3/4 y 2.8 m de subida a Planta Alta: 12.8 m medidos − 6 = 6.8 ml con el concepto de 3/4″.
    const recorrido = panel.locator(`[data-instalacion-de-la-zona="${rec.id}"]`);
    await recorrido.getByLabel('Diámetro de Recorrido hidráulico 4').selectOption('3/4');
    await recorrido.getByLabel('Subida de Recorrido hidráulico 4').fill('2.8');
    await recorrido.getByRole('button', { name: 'Guardar Recorrido hidráulico 4' }).click();
    await expect(panel.getByTestId('recorrido-resumen')).toContainText('Medido 12.80 m (10.00 de la línea + 2.80 de subida)');
    await expect(panel.getByTestId('recorrido-resumen')).toContainText('exceso 6.80 ml');
    await expect(panel.getByTestId('instalaciones-resumen')).toContainText('EJ-871 6.80 ml');
    expect((await lista()).find((x) => x.id === rec.id)).toMatchObject({ diametro: '3/4', subida_m: 2.8 });

    // Desconectar la regadera (3 m): su tubo vuelve al exceso.
    await recorrido.getByLabel(new RegExp(`Conectar regadera ${salidas[2]!.slice(0, 4)} a Recorrido hidráulico 4`)).uncheck();
    await recorrido.getByRole('button', { name: 'Guardar Recorrido hidráulico 4' }).click();
    await expect(panel.getByTestId('recorrido-resumen')).toContainText('exceso 9.80 ml');
    await expect.poll(async () => (await lista()).find((x) => x.id === rec.id)?.salidas_conectadas.length).toBe(2);

    // Un trazo mide una sola instalación y una salida alimenta un solo recorrido (422); el recorrido hidráulico no se conecta con una salida sanitaria.
    const repetido = await solicitarApi(request, 'control', 'POST', url, { elemento_clave: 'SAL-HID', trazo_id: linea, aparato: 'wc' });
    expect(repetido.status()).toBe(422);
    expect(await repetido.text()).toContain('ya mide otra');
    const doble = await solicitarApi(request, 'control', 'POST', url, { elemento_clave: 'REC-HID', trazo_id: otra, salidas_conectadas: [salidas[0]] });
    expect(doble.status()).toBe(422);
    expect(await doble.text()).toContain('otro recorrido');
    expect(await lista()).toHaveLength(4);

    // Asignar el recorrido a un espacio: su concepto sigue siendo una propuesta y no cuenta en ninguna partida.
    const espacio = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/espacios`, { nombre: 'Baño norte', tipo: 'otro' });
    await page.reload();
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaFinal = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaFinal.getByRole('button', { name: `Instalación hidrosanitaria de ${nombre}` }).click();
    const panel2 = zonaFinal.getByTestId('instalaciones-hidrosanitarias-de-la-zona');
    await panel2.getByLabel('Espacio de Recorrido hidráulico 4').selectOption(espacio.id);
    await expect.poll(async () => (await lista()).find((x) => x.id === rec.id)?.espacio_id).toBe(espacio.id);
    const filas = panel2.getByRole('table', { name: 'Lo que paga la instalación de cada espacio' }).locator('tr[data-espacio="Baño norte"][data-concepto="EJ-871"]');
    await expect(filas).toHaveCount(1);
    await expect(filas).toHaveAttribute('data-estado-de-partida', 'propuesto');

    // El concepto propuesto se ve en el recorrido (el ciclo es idempotente: se propone por la API si falta) y se quitan las instalaciones.
    await llamarApi(request, 'control', 'POST', '/biblioteca-de-elementos/instalacion-hidrosanitaria/REC-HID/propuestas/concepto');
    await page.reload();
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaConConcepto = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaConConcepto.getByRole('button', { name: `Instalación hidrosanitaria de ${nombre}` }).click();
    const panel3 = zonaConConcepto.getByTestId('instalaciones-hidrosanitarias-de-la-zona');
    await expect(panel3.locator(`[data-instalacion-de-la-zona="${rec.id}"]`).getByText(/EJ-871 · (autorizado|propuesto, pendiente)/)).toBeVisible();
    await panel3.getByRole('button', { name: 'Quitar Recorrido hidráulico 4' }).click();
    await expect(panel3.locator('[data-instalacion-de-la-zona]')).toHaveCount(3);
    await expect.poll(async () => (await lista()).length).toBe(3);
    // Quitar una salida deja a las demás con lo suyo.
    await panel3.getByRole('button', { name: 'Quitar Salida hidráulica 1' }).click();
    await expect.poll(async () => (await lista()).length).toBe(2);
    void zona;
  });

  test('Costos lee la instalación sin editarla y solo puede proponer los conceptos', async ({ page, request }) => {
    const { obra, actividad, plano, nombre, linea, url, salidas } = await prepararInstalacion(request, 'HE');
    await llamarApi(request, 'control', 'POST', url, { elemento_clave: 'REC-HID', trazo_id: linea, salidas_conectadas: salidas });
    await page.setViewportSize({ width: 1280, height: 1000 });
    // Costos puede proponer, y lo prueba su propia llamada a la API (idempotente por clave: crea lo que falte o reconoce lo ya propuesto; un 403 la haría fallar).
    // Las propuestas son de toda la organización y otros specs en paralelo las crean a su ritmo; dejarlas ya propuestas ANTES de abrir la página fija el
    // estado que se observa (sin botón de proponer) en lugar de depender del orden en que corrió cada spec.
    const propuesta = await solicitarApi(request, 'costos', 'POST', '/biblioteca-de-elementos/instalacion-hidrosanitaria/REC-HID/propuestas/concepto');
    expect(propuesta.ok(), `Costos propone: ${propuesta.status()} ${await propuesta.text()}`).toBeTruthy();
    await entrarComo(page, 'costos');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad.id}`);
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaEl = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaEl.getByRole('button', { name: `Instalación hidrosanitaria de ${nombre}` }).click();
    const panel = zonaEl.getByTestId('instalaciones-hidrosanitarias-de-la-zona');
    await expect(panel.locator('[data-instalacion-de-la-zona]')).toHaveCount(4);
    await expect(panel.getByLabel('Aparato de Salida hidráulica 1')).toBeDisabled();
    await expect(panel.getByLabel('Diámetro de Recorrido hidráulico 4')).toBeDisabled();
    await expect(panel.getByLabel('Espacio de Salida hidráulica 1')).toBeDisabled();
    await expect(panel.getByRole('button', { name: /^Quitar / })).toHaveCount(0);
    await expect(panel.getByRole('button', { name: /^Guardar / })).toHaveCount(0);
    // Resumen (siempre presente) y botón (solo si falta proponer) son cosas distintas: se afirman por separado, ya sin depender de lo que otro spec haya propuesto.
    await expect(panel.getByTestId('instalaciones-resumen')).toBeVisible();
    await expect(panel.getByRole('button', { name: 'Proponer los conceptos de tubería' })).toHaveCount(0);
  });
});
