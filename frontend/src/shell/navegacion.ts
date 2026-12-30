/**
 * Navegación por rol.
 *
 * Spec §5.1 (sidebar por rol) · §5.3 (pantallas compartidas) · §4 (alcance).
 *
 * Las pantallas compartidas —Torre, Incidencias, Ruta crítica, Cierres,
 * Estimación, Evaluación, Expediente, Presupuesto, Rendimientos, Avance— se
 * implementan **una sola vez** y cambian comportamiento por rol y alcance
 * (§5.3). Por eso este archivo mapea rol → qué se muestra, y no existe una
 * copia de cada pantalla por rol.
 */

import type { LucideIcon } from 'lucide-react';
import {
  Blocks,
  Boxes,
  BookOpen,
  Building2,
  CalendarClock,
  ClipboardCheck,
  ClipboardList,
  FileEdit,
  FileSpreadsheet,
  FileText,
  FolderTree,
  GanttChartSquare,
  GitBranch,
  HardHat,
  Home,
  Layers,
  LineChart,
  ListChecks,
  Package,
  Ruler,
  Scale,
  Settings,
  ShieldCheck,
  Star,
  Trash2,
  Truck,
  Upload,
  Users,
} from 'lucide-react';

export type Rol = 'residente' | 'supervisor' | 'control_obra' | 'super_intendente' | 'costos' | 'proyectos';

export interface ItemNav {
  /** Ruta de React Router. */
  readonly a: string;
  readonly etiqueta: string;
  readonly icono: LucideIcon;
  /** Solo lectura para este rol (ej. Control de materiales para el Residente). */
  readonly soloLectura?: boolean;
}

export interface SeccionNav {
  readonly titulo: string;
  readonly items: readonly ItemNav[];
}

/** Cuántos asuntos esperan a la persona en una entrada del menú, y qué son. */
export type Pendientes = Readonly<Record<string, { readonly n: number; readonly que: string } | undefined>>;

/** Etiqueta legible del rol, para la barra superior. */
export const NOMBRE_ROL: Record<Rol, string> = {
  residente: 'Residente de obra',
  supervisor: 'Supervisor de obra',
  control_obra: 'Control de obra',
  super_intendente: 'Super intendente de obra',
  costos: 'Costos',
  proyectos: 'Proyectos',
};

/** Alcance del rol, tal como lo impone RLS (§4). Se muestra como contexto. */
export const ALCANCE_ROL: Record<Rol, string> = {
  residente: 'Sus obras',
  supervisor: 'Sus clusters',
  control_obra: 'Proyectos asignados',
  super_intendente: 'Todos los proyectos',
  costos: 'Todas las obras, sin privilegios de Control',
  proyectos: 'Presupuestos y catálogo de precios',
};

const RESIDENTE: readonly SeccionNav[] = [
  {
    titulo: 'Mi trabajo',
    items: [
      { a: '/obras', etiqueta: 'Mis obras', icono: Home },
      { a: '/frentes', etiqueta: 'Frentes de obra', icono: Layers },
      { a: '/avances', etiqueta: 'Avances', icono: LineChart },
      { a: '/comprobaciones', etiqueta: 'Comprobación', icono: ClipboardCheck },
      { a: '/desviaciones', etiqueta: 'Desviaciones', icono: Scale },
      { a: '/cierre-frentes', etiqueta: 'Cierre de frentes', icono: ListChecks },
      { a: '/partes', etiqueta: 'Partes', icono: Layers },
      { a: '/reprogramaciones', etiqueta: 'Reprogramaciones', icono: CalendarClock },
      { a: '/incidencias', etiqueta: 'Mis incidencias', icono: ClipboardList },
      { a: '/extra-catalogo', etiqueta: 'Extra-catálogo', icono: FolderTree },
      { a: '/solicitudes-cambio', etiqueta: 'Solicitud de cambio', icono: FileEdit },
      // Pide y consulta cómo quedó; quien resuelve es Control (§4)
      { a: '/control-cambio', etiqueta: 'Control de cambio', icono: FileEdit, soloLectura: true },
      { a: '/ruta-critica', etiqueta: 'Mi ruta crítica', icono: GitBranch },
      {
        a: '/materiales',
        etiqueta: 'Control de materiales',
        icono: Package,
        soloLectura: true,
      },
      { a: '/materiales-semana', etiqueta: 'Materiales de la semana', icono: Truck },
      { a: '/insumos-programados', etiqueta: 'Insumos programados', icono: Boxes },
      { a: '/planeacion', etiqueta: 'Cuadrillas por frente', icono: HardHat },
      { a: '/cuantificador', etiqueta: 'Cuantificador', icono: Ruler },
    ],
  },
  {
    titulo: 'Reportes',
    items: [
      { a: '/evaluaciones', etiqueta: 'Autoevaluación', icono: Star },
      { a: '/estimacion', etiqueta: 'Guía de estimación', icono: FileSpreadsheet },
      { a: '/expediente', etiqueta: 'Expediente técnico', icono: FileText },
    ],
  },
];

const SUPERVISOR: readonly SeccionNav[] = [
  {
    titulo: 'Control supervisión',
    items: [
      { a: '/torre', etiqueta: 'Torre de control', icono: Building2 },
      { a: '/incidencias', etiqueta: 'Incidencias', icono: ClipboardList },
      { a: '/cierres', etiqueta: 'Solicitudes de cierre', icono: ClipboardCheck },
      // Precio por m² de la obra: lo consulta, no lo fija (el servidor niega PUT y DELETE)
      { a: '/precio-m2', etiqueta: 'Precio por m²', icono: FileSpreadsheet, soloLectura: true },
      { a: '/comprobaciones', etiqueta: 'Comprobación', icono: ClipboardCheck },
      { a: '/desviaciones', etiqueta: 'Desviaciones', icono: Scale },
      { a: '/cierre-frentes', etiqueta: 'Cierre de frentes', icono: ListChecks },
      { a: '/partes', etiqueta: 'Partes', icono: Layers },
      { a: '/reprogramaciones', etiqueta: 'Reprogramaciones', icono: CalendarClock },
      { a: '/ruta-critica', etiqueta: 'Ruta crítica', icono: GitBranch },
    ],
  },
  {
    titulo: 'Equipo',
    // Asignaciones es solo web: no aparece en el móvil (§5.2)
    items: [{ a: '/asignaciones', etiqueta: 'Asignaciones', icono: Users }],
  },
  {
    titulo: 'Obras',
    items: [
      { a: '/obras', etiqueta: 'Obras supervisadas', icono: Home },
      { a: '/materiales-semana', etiqueta: 'Materiales de la semana', icono: Truck },
      { a: '/insumos-programados', etiqueta: 'Insumos programados', icono: Boxes },
      { a: '/planeacion', etiqueta: 'Cuadrillas por frente', icono: HardHat },
      { a: '/cuantificador', etiqueta: 'Cuantificador', icono: Ruler },
    ],
  },
];

const CONTROL_OBRA: readonly SeccionNav[] = [
  {
    titulo: 'Control de obra',
    items: [
      { a: '/torre', etiqueta: 'Torre de control', icono: Building2 },
      { a: '/incidencias', etiqueta: 'Incidencias', icono: ClipboardList },
      // Control valida y comenta; NO autoriza (§4)
      { a: '/cierres', etiqueta: 'Cierres', icono: ClipboardCheck },
      // Control SÍ autoriza aquí — es distinto del cierre (§11.3)
      { a: '/solicitudes-cambio', etiqueta: 'Solicitud de cambio', icono: FileEdit },
      // Precio por m² pactado de la obra: la referencia con la que se cotizan las ampliaciones (S5)
      { a: '/precio-m2', etiqueta: 'Precio por m²', icono: FileSpreadsheet },
      { a: '/control-cambio', etiqueta: 'Control de cambio', icono: FileEdit },
      { a: '/comprobaciones', etiqueta: 'Comprobación', icono: ClipboardCheck },
      { a: '/desviaciones', etiqueta: 'Desviaciones', icono: Scale },
      { a: '/cierre-frentes', etiqueta: 'Cierre de frentes', icono: ListChecks },
      { a: '/partes', etiqueta: 'Partes', icono: Layers },
      { a: '/reprogramaciones', etiqueta: 'Reprogramaciones', icono: CalendarClock },
      { a: '/ruta-critica', etiqueta: 'Ruta crítica', icono: GitBranch },
    ],
  },
  {
    titulo: 'Control de materiales',
    items: [
      { a: '/materiales/salidas', etiqueta: 'Salidas de almacén', icono: Truck },
      { a: '/materiales/consumo', etiqueta: 'Consumo vs presupuesto', icono: Package },
      { a: '/materiales-semana', etiqueta: 'Materiales de la semana', icono: Truck },
      { a: '/insumos-programados', etiqueta: 'Insumos programados', icono: Boxes },
      { a: '/planeacion', etiqueta: 'Cuadrillas por frente', icono: HardHat },
      { a: '/cuantificador', etiqueta: 'Cuantificador', icono: Ruler },
    ],
  },
  {
    // El §11.2 la marca «móvil · Control de obra», pero el móvil es la Fase 15
    // y sin esta entrada el expediente llega al cierre de obra sin evidencia de
    // calidad (§11.3 D).
    titulo: 'Calidad',
    items: [{ a: '/revisiones', etiqueta: 'Revisión física', icono: ClipboardCheck }],
  },
  {
    titulo: 'Reportes',
    items: [
      { a: '/evaluaciones', etiqueta: 'Evaluaciones', icono: Star },
      { a: '/estimacion', etiqueta: 'Guía estimado', icono: FileSpreadsheet },
      { a: '/expediente', etiqueta: 'Expediente técnico', icono: FileText },
      { a: '/rendimientos', etiqueta: 'Rendimientos', icono: LineChart },
    ],
  },
  {
    // El §5.1 dice que el alta de usuarios la hace Control de obra; hasta la
    // Fase 7 esa promesa no tenía pantalla y había que insertar filas en SQL.
    titulo: 'Equipo',
    items: [
      { a: '/config/equipo', etiqueta: 'Usuarios', icono: Users },
      { a: '/asignaciones', etiqueta: 'Asignaciones', icono: Users },
    ],
  },
  {
    titulo: 'Configuración',
    items: [
      { a: '/config/programas-base', etiqueta: 'Programas base', icono: GitBranch },
      // La otra lectura del mismo programa base: tabla jerárquica + Gantt
      // (§7.4). Entrada propia y no subruta de la anterior porque las dos son
      // vistas hermanas del mismo dato y se entra a una o a la otra.
      { a: '/config/programa-gantt', etiqueta: 'Programa base · Gantt', icono: GanttChartSquare },
      { a: '/config/presupuesto', etiqueta: 'Presupuesto', icono: FileSpreadsheet },
      { a: '/config/creador-obra', etiqueta: 'Creador de obra', icono: Building2 },
      { a: '/config/prototipos', etiqueta: 'Prototipos', icono: Layers },
      // Qué etapas lleva cada frente: solo Control de obra lo cambia (0045)
      { a: '/frentes', etiqueta: 'Frentes de obra', icono: Layers },
      { a: '/hojas-de-presupuesto', etiqueta: 'Presupuestos a clientes', icono: FileText },
      // Los precios con sus versiones (0223). Los catálogos de abajo son sus insumos, unidades y altas.
      { a: '/catalogo-global', etiqueta: 'Catálogo global', icono: BookOpen },
      { a: '/config/catalogos', etiqueta: 'Catálogos', icono: FolderTree },
      { a: '/config/ensambles', etiqueta: 'Ensambles', icono: Blocks },
      { a: '/config/cargas', etiqueta: 'Cargas de datos', icono: Upload },
      { a: '/config/pendientes', etiqueta: 'Pendientes por autorizar', icono: ClipboardCheck },
      {
        a: '/config/reiniciar-organizacion',
        etiqueta: 'Reiniciar organización',
        icono: Trash2,
      },
    ],
  },
];

const SUPER_INTENDENTE: readonly SeccionNav[] = [
  {
    titulo: 'Control general',
    items: [
      { a: '/torre', etiqueta: 'Torre de control', icono: Building2 },
      // Cierre de obra final: participan todos los roles (§6)
      { a: '/cierres-obra', etiqueta: 'Cierres de obra', icono: ShieldCheck },
      { a: '/incidencias', etiqueta: 'Incidencias', icono: ClipboardList },
      { a: '/solicitudes-cambio', etiqueta: 'Solicitud de cambio', icono: FileEdit },
      // Entrega de lo autorizado al ERP externo: el Super intendente exporta (0212), no autoriza (S6)
      { a: '/entrega-al-erp', etiqueta: 'Entrega al ERP', icono: FileText },
      // Precio por m² de la obra: lo consulta, no lo fija (el servidor niega PUT y DELETE)
      { a: '/precio-m2', etiqueta: 'Precio por m²', icono: FileSpreadsheet, soloLectura: true },
      { a: '/control-cambio', etiqueta: 'Control de cambio', icono: FileEdit },
      { a: '/comprobaciones', etiqueta: 'Comprobación', icono: ClipboardCheck },
      { a: '/desviaciones', etiqueta: 'Desviaciones', icono: Scale },
      { a: '/cierre-frentes', etiqueta: 'Cierre de frentes', icono: ListChecks },
      { a: '/partes', etiqueta: 'Partes', icono: Layers },
      { a: '/reprogramaciones', etiqueta: 'Reprogramaciones', icono: CalendarClock },
      { a: '/ruta-critica', etiqueta: 'Ruta crítica', icono: GitBranch },
      { a: '/avance-proyecto', etiqueta: 'Avance de proyecto', icono: LineChart },
    ],
  },
  {
    titulo: 'Equipo',
    items: [
      { a: '/equipo', etiqueta: 'Usuarios', icono: Users },
      { a: '/asignaciones', etiqueta: 'Asignaciones', icono: Users },
    ],
  },
  {
    titulo: 'Presupuesto',
    items: [
      { a: '/presupuesto', etiqueta: 'Presupuesto de obras', icono: FileSpreadsheet },
      { a: '/hojas-de-presupuesto', etiqueta: 'Presupuestos a clientes', icono: FileText, soloLectura: true },
      { a: '/catalogo-global', etiqueta: 'Catálogo global', icono: BookOpen, soloLectura: true },
      { a: '/rendimientos', etiqueta: 'Rendimientos de obra', icono: LineChart },
      { a: '/materiales-semana', etiqueta: 'Materiales de la semana', icono: Truck },
      { a: '/insumos-programados', etiqueta: 'Insumos programados', icono: Boxes },
      { a: '/planeacion', etiqueta: 'Cuadrillas por frente', icono: HardHat },
      { a: '/cuantificador', etiqueta: 'Cuantificador', icono: Ruler },
      { a: '/bitacora', etiqueta: 'Bitácora de eventos', icono: FileText },
      { a: '/procesos', etiqueta: 'Mejora de procesos', icono: Settings },
    ],
  },
  {
    titulo: 'Reportes',
    items: [
      { a: '/evaluaciones', etiqueta: 'Evaluaciones finales', icono: Star },
      { a: '/estimacion', etiqueta: 'Estimado total', icono: FileSpreadsheet },
      { a: '/avance-total', etiqueta: 'Avance total', icono: LineChart },
      { a: '/programas', etiqueta: 'Programas de obra', icono: GitBranch },
      { a: '/expediente', etiqueta: 'Expediente técnico', icono: FileText },
    ],
  },
];

/**
 * Costos (D-575): cuantifica y forma el presupuesto, y autoriza lo cuantificado (Control lo valida
 * al final). **Ve todas las obras, sin las funciones ni los privilegios de Control.**
 */
const COSTOS: readonly SeccionNav[] = [
  {
    titulo: 'Presupuesto',
    items: [
      { a: '/obras', etiqueta: 'Obras', icono: Home, soloLectura: true },
      { a: '/cuantificador', etiqueta: 'Cuantificador', icono: Ruler },
      // S4: Costos ve la ingeniería para compras de lo que Control autorizó (solo lectura).
      { a: '/solicitudes-cambio', etiqueta: 'Solicitud de cambio', icono: FileEdit, soloLectura: true },
      { a: '/partes', etiqueta: 'Partes', icono: Layers },
      { a: '/desviaciones', etiqueta: 'Desviaciones', icono: Scale },
      { a: '/config/presupuesto', etiqueta: 'Presupuesto', icono: FileSpreadsheet },
      { a: '/hojas-de-presupuesto', etiqueta: 'Presupuestos a clientes', icono: FileText },
      // Costos prepara los precios; los autoriza Control de obra (0223)
      { a: '/catalogo-global', etiqueta: 'Catálogo global', icono: BookOpen },
      // Entrega de lo autorizado por solicitudes de cambio al ERP externo (S6, D-660)
      { a: '/entrega-al-erp', etiqueta: 'Entrega al ERP', icono: FileText },
      // Precio por m² pactado de la obra (S5): referencia de las ampliaciones
      { a: '/precio-m2', etiqueta: 'Precio por m²', icono: FileSpreadsheet },
    ],
  },
];

/** Proyectos (0222): arma presupuestos y cotizaciones para el cliente. Consulta precios, no los fija, y no ve obras. */
const PROYECTOS: readonly SeccionNav[] = [
  {
    titulo: 'Presupuesto',
    items: [
      { a: '/hojas-de-presupuesto', etiqueta: 'Presupuestos a clientes', icono: FileText },
      { a: '/catalogo-global', etiqueta: 'Catálogo global', icono: BookOpen, soloLectura: true },
    ],
  },
];

const POR_ROL: Record<Rol, readonly SeccionNav[]> = {
  costos: COSTOS,
  proyectos: PROYECTOS,
  residente: RESIDENTE,
  supervisor: SUPERVISOR,
  control_obra: CONTROL_OBRA,
  super_intendente: SUPER_INTENDENTE,
};

/** Secciones del sidebar para un rol (§5.1). */
export function navegacionDe(rol: Rol): readonly SeccionNav[] {
  return POR_ROL[rol];
}

/** A dónde entra cada rol. Proyectos no ve obras: la Torre le saldría vacía. */
export function rutaInicial(rol: Rol): string {
  if (rol === 'residente') return '/obras';
  return rol === 'proyectos' ? '/catalogo-global' : '/torre';
}

/**
 * ¿Este rol puede entrar a esta ruta?
 *
 * Es una guarda de **UX**, no de seguridad: la frontera real son RLS (§12.4)
 * y el RBAC del backend. Sirve para no mostrar un 403 evitable.
 */
export function rutaPermitida(rol: Rol, ruta: string): boolean {
  return POR_ROL[rol].some((seccion) =>
    seccion.items.some((item) => ruta === item.a || ruta.startsWith(`${item.a}/`)),
  );
}

export const TABS_MOVILES = 4;
/**
 * Cuántas entradas caben abajo en un teléfono.
 *
 * Cuatro, no cinco: con el ancho de un teléfono chico (360px) la quinta parte
 * el texto en dos renglones y la barra deja de leerse de un vistazo, que es lo
 * único que una tab bar aporta sobre un menú.
 */

/**
 * Las entradas que van en la barra inferior del móvil (§12.10 `.mobile-tabbar`).
 *
 * Son **las primeras de su sidebar**, no una lista aparte: el §5.1 ya ordenó
 * cada rol poniendo primero lo que más usa, y mantener dos listas garantiza
 * que un día digan cosas distintas. El resto de las entradas sigue estando a
 * un toque, en el cajón que abre la barra superior.
 */
export function tabsDe(rol: Rol): readonly ItemNav[] {
  return POR_ROL[rol].flatMap((seccion) => seccion.items).slice(0, TABS_MOVILES);
}

export interface CuentaDePrecios {
  readonly pedidos: number;
  readonly por_autorizar: number;
  readonly resueltos: number;
}

/** Los roles que consultan precios (0223, 0225). A los demás el servidor les responde 403. */
export const CONSULTA_PRECIOS: readonly Rol[] = ['proyectos', 'costos', 'control_obra', 'super_intendente'];

/** Los precios que le tocan a cada quien: a Costos los pedidos, a Control de obra también los que autoriza, y a quien pidió, los resueltos. */
export function pendientesDePrecios(rol: Rol, cuenta: CuentaDePrecios | undefined): Pendientes {
  if (!cuenta) return {};
  const dichos = (partes: readonly (readonly [number, string, string])[]) => {
    const hay = partes.filter(([n]) => n > 0);
    if (hay.length === 0) return undefined;
    return { n: hay.reduce((suma, [n]) => suma + n, 0), que: hay.map(([n, uno, varios]) => `${n} ${n === 1 ? uno : varios}`).join(' y ') };
  };
  const pedidos = [cuenta.pedidos, 'precio pedido', 'precios pedidos'] as const;
  const porAutorizar = [cuenta.por_autorizar, 'precio por autorizar', 'precios por autorizar'] as const;
  return {
    '/catalogo-global': rol === 'costos' ? dichos([pedidos]) : rol === 'control_obra' ? dichos([pedidos, porAutorizar]) : undefined,
    '/hojas-de-presupuesto': dichos([[cuenta.resueltos, 'precio que pediste ya tiene respuesta', 'precios que pediste ya tienen respuesta']]),
  };
}
