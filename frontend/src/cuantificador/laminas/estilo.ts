/** La tinta de las láminas. Los grosores van en décimas de milímetro. Una lámina siempre es blanca: no depende del tema de la pantalla. */

export const FAMILIA = 'Plex Lamina';

export const ESTILO = [
  `text{font-family:"${FAMILIA}";fill:#14181f}`,
  'path,rect,circle,ellipse{fill:none}',
  '.papel{fill:#ffffff}',
  '.gris-t{fill:#5a6473}.blanco-t{fill:#ffffff}',
  '.p50{stroke:#14181f;stroke-width:5}.p35{stroke:#14181f;stroke-width:3.5}.p25{stroke:#14181f;stroke-width:2.5}.p18{stroke:#14181f;stroke-width:1.8}',
  '.fino{stroke:#5a6473;stroke-width:1.2}.tenue{stroke:#8f98a5;stroke-width:1}',
  '.lleno{fill:#14181f}.blanco{fill:#ffffff}.suave{fill:#eceef1}',
  '.eje{stroke:#8f98a5;stroke-width:1.2;stroke-dasharray:34 8 5 8}',
  '.guion{stroke:#5a6473;stroke-width:1.8;stroke-dasharray:11 7}',
  '.punteada{stroke:#5a6473;stroke-width:1.5;stroke-dasharray:6 5}',
  // El fondo tenue de las láminas de acabados e instalaciones: solo para ubicar.
  '.f-muro-borde{stroke:#8f98a5;stroke-width:3.5}.f-muro{fill:#dfe2e7}.f-castillo{fill:#98a1ae}.f-linea{stroke:#8f98a5;stroke-width:1.3}',
  '.f-blanco{fill:#ffffff}.f-texto{fill:#7b8494}',
  // Acabados: la seña de cada piso, las figuras y la línea del azulejo.
  '.sena{stroke:#aab2bf;stroke-width:1.2}.sena-guion{stroke:#8f98a5;stroke-width:1.4;stroke-dasharray:14 10}.sena-punto{fill:#8f98a5}',
  '.sena-borde{stroke:#5a6473;stroke-width:2;stroke-dasharray:4 5}.figura{stroke:#14181f;stroke-width:2;fill:#ffffff}',
  '.con-azulejo{stroke:#14181f;stroke-width:10}',
  // Instalaciones: cada servicio con su tinta y su tipo de línea, para que se distingan también en blanco y negro.
  ...Object.entries({ el: '#7a45c4', af: '#1f77d0', ac: '#cf4226', dr: '#8d6235', ch: '#117f74', td: '#4353b5', gris: '#98a1ae', tinta: '#14181f' }).map(
    ([k, c]) =>
      `.i-${k}{stroke:${c};stroke-width:3.5;stroke-linecap:round}.i-${k}-grueso{stroke:${c};stroke-width:7;stroke-linecap:round}.i-${k}-t{fill:${c}}` +
      `.s-${k}-c{stroke:${c};stroke-width:2.2;fill:#ffffff}.s-${k}-l{stroke:${c};stroke-width:2.2;stroke-linecap:round}` +
      `.s-${k}-f{stroke:${c};stroke-width:1.3}.s-${k}-t{fill:${c}}`,
  ),
  '.i-corte{stroke-dasharray:18 11;stroke-linecap:butt}.i-punto{stroke-dasharray:2 9}.i-raya-punto{stroke-dasharray:24 9 3 9;stroke-linecap:butt}',
  '.i-medio{stroke-width:5}.i-corto{stroke-dasharray:9 6;stroke-linecap:butt}',
  // Muros: el contorno se dibuja grueso y el relleno blanco encima tapa los cruces; después va el achurado de su material.
  '.muro-chico{fill:#b9c0ca}',
  '.muro-borde{stroke:#14181f;stroke-width:7;stroke-linejoin:miter}.muro-fondo{fill:#ffffff}',
  '.h-tabique{stroke:#b5674a;stroke-width:1.1}.h-cantera{stroke:#a75f68;stroke-width:1.1}.h-sillar{stroke:#a8862f;stroke-width:1.1}',
  '.h-block{stroke:#5a6473;stroke-width:1.1}.h-concreto{stroke:#5a6473;stroke-width:1;fill:#5a6473}',
  '.k-pieza{fill:#14181f;stroke:#14181f;stroke-width:1}.k-estribo{stroke:#ffffff;stroke-width:1}.k-varilla{fill:#ffffff}',
  // Vanos: las clases de `../dibujo/vanos`, en tinta de papel.
  '.v-corte{fill:#ffffff}.v-jamba{stroke:#14181f;stroke-width:2.6}.v-umbral{stroke:#8f98a5;stroke-width:1.1}',
  '.v-chambrana{fill:#dcc59d;stroke:#14181f;stroke-width:1.3}.v-hoja{fill:#f3e6cc;stroke:#14181f;stroke-width:1.8}.v-arco{stroke:#5a6473;stroke-width:1.3}',
  '.v-barre{fill:none}.v-gozne{fill:#14181f}.v-chapa{stroke:#14181f;stroke-width:1}',
  '.v-vidrio{fill:#e1f0fa}.v-borde{stroke:#14181f;stroke-width:1.3}.v-cristal{fill:#ffffff;stroke:#2468a2;stroke-width:1.3}.v-luna{stroke:#2468a2;stroke-width:1.2}',
  '.v-montante{fill:#2468a2}.v-poste{fill:#14181f}.v-riel{fill:#ffffff;stroke:#5a6473;stroke-width:1}',
  '.v-flecha{stroke:#14181f;stroke-width:1.2;fill:none}.v-proy{stroke:#5a6473;stroke-width:1.5;stroke-dasharray:9 6;fill:none}',
  '.v-cantera{fill:#f4e3e5;stroke:#a75f68;stroke-width:1}',
  // El vano de frente (`../dibujo/lamina`): va en un grupo a doble escala, así que sus grosores son la mitad.
  '.lam-cantera{fill:#f4e3e5;stroke:#a75f68;stroke-width:.6}.lam-sombra{fill:none}.lam-caida{fill:none}',
  '.lam-boquilla{fill:#eceef1;stroke:#8f98a5;stroke-width:.5}.lam-canto{fill:#eceef1;stroke:#5a6473;stroke-width:.5}.lam-piso{fill:#eceef1}',
  '.lam-chambrana{fill:#dcc59d;stroke:#14181f;stroke-width:.7}.lam-hoja{fill:#f9f4e8;stroke:#14181f;stroke-width:.8}',
  '.lam-aluminio{fill:#ffffff;stroke:#14181f;stroke-width:.7}.lam-vidrio{fill:#e1f0fa;stroke:#2468a2;stroke-width:.5}.lam-brillo{stroke:none}',
  '.lam-metal{fill:#14181f}.lam-trazo{fill:none;stroke:#14181f;stroke-width:1}.lam-sellado{fill:none;stroke:#2468a2;stroke-width:1.2;stroke-dasharray:4 2}',
  '.lam-abre{fill:none;stroke:#14181f;stroke-width:.8;stroke-dasharray:4 3}',
  '.lam-cota{fill:none;stroke:#5a6473;stroke-width:.6}.lam-suelo{fill:none;stroke:#14181f;stroke-width:1.8}',
]
  .map((regla) => regla.replace(/(^|\})([^{}]+)\{/g, (_, fin: string, selectores: string) => `${fin}${selectores.split(',').map((s) => `.lamina ${s}`).join(',')}{`))
  .join('');
