"""Construcción de casos de uso para los endpoints.

Spec §12.11 (el borde ensambla; la aplicación no sabe cómo).

Cada función es una dependencia de FastAPI que arma un caso de uso con
implementaciones concretas de sus puertos, a partir de la sesión con RLS ya
fijado (`SesionRLS`, `adapters/api/dependencias.py`). Los routers dependen de
estas funciones, nunca construyen un repositorio SQL directamente: así el
router solo conoce el caso de uso (aplicación), no `adapters.repos`.
"""

from __future__ import annotations

import inspect
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.adapters.api.avisos import suscribir_avisos
from obractrl.adapters.api.dependencias import (
    ContextoActual,
    SesionRLS,
    _bearer,
    contexto_actual,
    sesion_rls,
)
from obractrl.adapters.excel.cargadores import TipoDeCargaSinCargador, cargador_para
from obractrl.adapters.repos.acabados_de_espacio_sql import (
    RepositorioAcabadosDeEspacioSQL,
)
from obractrl.adapters.repos.aceptacion_sql import RepositorioAceptacionSQL
from obractrl.adapters.repos.actividades_sql import RepositorioActividadesSQL
from obractrl.adapters.repos.alineacion_de_hojas_sql import (
    RepositorioAlineacionDeHojasSQL,
)
from obractrl.adapters.repos.ampliacion_de_obra_sql import RepositorioAmpliacionesSQL
from obractrl.adapters.repos.apoyo_de_hojas_sql import RepositorioApoyoDeHojasSQL
from obractrl.adapters.repos.arbol_de_obra_sql import RepositorioArbolDeObraSQL
from obractrl.adapters.repos.arbol_sql import RepositorioArbolSQL
from obractrl.adapters.repos.artefactos_generales_sql import (
    RepositorioArtefactosGeneralesSQL,
)
from obractrl.adapters.repos.asignaciones_sql import RepositorioAsignacionesSQL
from obractrl.adapters.repos.calendario_sql import RepositorioCalendarioSQL
from obractrl.adapters.repos.cambio_de_unidad_sql import RepositorioCambioDeUnidadSQL
from obractrl.adapters.repos.capas_de_muro_sql import RepositorioCapasDeMuroSQL
from obractrl.adapters.repos.cargas_sql import RepositorioCargasSQL
from obractrl.adapters.repos.carpinteria_sql import RepositorioCarpinteriaSQL
from obractrl.adapters.repos.castillos_de_la_red_sql import RepositorioCastillosDeRedSQL
from obractrl.adapters.repos.catalogo_guia_sql import RepositorioCatalogoGuiaSQL
from obractrl.adapters.repos.catalogos_de_artefacto_sql import (
    RepositorioCatalogosDeArtefactoSQL,
)
from obractrl.adapters.repos.cierres_frente_sql import RepositorioCierresDeFrenteSQL
from obractrl.adapters.repos.cierres_obra_sql import RepositorioCierresDeObraSQL
from obractrl.adapters.repos.cierres_sql import RepositorioCierresSQL
from obractrl.adapters.repos.cimentacion_de_red_sql import RepositorioCimentacionDeRedSQL
from obractrl.adapters.repos.cimiento_de_zona_sql import RepositorioCimientosDeZonaSQL
from obractrl.adapters.repos.circuitos_electricos_sql import (
    RepositorioCircuitosElectricosSQL,
)
from obractrl.adapters.repos.clusters_sql import RepositorioClustersSQL
from obractrl.adapters.repos.comprobacion_sql import RepositorioComprobacionesSQL
from obractrl.adapters.repos.conceptos_sql import RepositorioConceptosSQL
from obractrl.adapters.repos.configuracion_sql import RepositorioConfiguracionSQL
from obractrl.adapters.repos.confirmaciones_sql import RepositorioConfirmacionesSQL
from obractrl.adapters.repos.contratistas_sql import RepositorioContratistasSQL
from obractrl.adapters.repos.control_cambio_sql import RepositorioControlCambioSQL
from obractrl.adapters.repos.correcciones_de_catalogo_sql import (
    RepositorioCorreccionesDeCatalogoSQL,
)
from obractrl.adapters.repos.cuadrillas_sql import RepositorioCuadrillasSQL
from obractrl.adapters.repos.cuantificacion_sql import (
    RepositorioElementosSQL,
    RepositorioEnlacesCuantificacionSQL,
    RepositorioEnlacesDeHojaSQL,
    RepositorioMatricesSQL,
    RepositorioMedicionesSQL,
    RepositorioNotasPlanoSQL,
    RepositorioPlanosSQL,
    RepositorioTrazosSQL,
)
from obractrl.adapters.repos.dejar_de_contar_sql import RepositorioSalidasQueCuentanSQL
from obractrl.adapters.repos.desviaciones_sql import RepositorioDesviacionesSQL
from obractrl.adapters.repos.diseno_de_prototipo_sql import (
    RepositorioDisenoDePrototipoSQL,
)
from obractrl.adapters.repos.ediciones_de_programa_sql import (
    RepositorioEdicionesDeProgramaSQL,
)
from obractrl.adapters.repos.elementos_parametricos_sql import (
    RepositorioElementosParametricosSQL,
)
from obractrl.adapters.repos.ensambles_sql import RepositorioEnsamblesSQL
from obractrl.adapters.repos.escalera_de_zona_sql import RepositorioEscalerasDeZonaSQL
from obractrl.adapters.repos.espacios_prototipo_sql import RepositorioEspaciosPrototipoSQL
from obractrl.adapters.repos.espacios_sql import RepositorioEspaciosSQL
from obractrl.adapters.repos.especialidades_sql import (
    RepositorioEspecialidadesSQL,
)
from obractrl.adapters.repos.estimaciones_sql import RepositorioEstimacionesSQL
from obractrl.adapters.repos.evaluaciones_sql import RepositorioEvaluacionesSQL
from obractrl.adapters.repos.expediente_sql import RepositorioExpedienteSQL
from obractrl.adapters.repos.familias_sql import RepositorioFamiliasSQL
from obractrl.adapters.repos.frentes_sql import RepositorioFrentesSQL
from obractrl.adapters.repos.generacion_ensamble_sql import (
    RepositorioGeneracionDePresupuestoSQL,
)
from obractrl.adapters.repos.hojas_de_presupuesto_sql import RepositorioHojasSQL
from obractrl.adapters.repos.incidencias_sql import RepositorioIncidenciasSQL
from obractrl.adapters.repos.ingenieria_de_solicitud_sql import (
    RepositorioIngenieriaDeSolicitudSQL,
)
from obractrl.adapters.repos.ingenieria_lote_insumos_sql import (
    RepositorioIngenieriaLoteInsumosSQL,
)
from obractrl.adapters.repos.instalacion_electrica_de_zona_sql import (
    RepositorioInstalacionesElectricasDeZonaSQL,
)
from obractrl.adapters.repos.instalacion_gas_de_zona_sql import (
    RepositorioInstalacionesDeGasDeZonaSQL,
)
from obractrl.adapters.repos.instalacion_hidrosanitaria_de_zona_sql import (
    RepositorioInstalacionesHidrosanitariasDeZonaSQL,
)
from obractrl.adapters.repos.insumos_de_elemento_sql import (
    RepositorioInsumosDeElementoSQL,
)
from obractrl.adapters.repos.insumos_sql import RepositorioInsumosSQL
from obractrl.adapters.repos.laminas_sql import RepositorioLaminasSQL
from obractrl.adapters.repos.mano_de_obra_opus_sql import RepositorioManoDeObraOpusSQL
from obractrl.adapters.repos.materiales_sql import RepositorioMaterialesSQL
from obractrl.adapters.repos.matriz_de_losa_sql import RepositorioElementosDeLosaSQL
from obractrl.adapters.repos.muebles_sql import RepositorioMueblesSQL
from obractrl.adapters.repos.muro_de_concreto_de_zona_sql import (
    RepositorioMurosDeConcretoDeZonaSQL,
)
from obractrl.adapters.repos.niveles_de_obra_sql import RepositorioNivelesDeObraSQL
from obractrl.adapters.repos.niveles_de_piso_a_techo_sql import (
    RepositorioNivelesDePisoATechoSQL,
)
from obractrl.adapters.repos.niveles_etapas_sql import RepositorioNivelesEtapasSQL
from obractrl.adapters.repos.obras_sql import RepositorioObrasSQL
from obractrl.adapters.repos.organizacion_sql import RepositorioOrganizacionSQL
from obractrl.adapters.repos.origenes_de_instalacion_sql import (
    RepositorioOrigenesDeInstalacionSQL,
)
from obractrl.adapters.repos.parametrico_sql import RepositorioParametricoSQL
from obractrl.adapters.repos.partes_sql import RepositorioPartesSQL
from obractrl.adapters.repos.planeacion_sql import RepositorioPlaneacionSQL
from obractrl.adapters.repos.plantillas_de_muro_sql import (
    RepositorioPlantillasDeMuroSQL,
)
from obractrl.adapters.repos.presupuestos_sql import RepositorioPresupuestosSQL
from obractrl.adapters.repos.programas_sql import RepositorioProgramasSQL
from obractrl.adapters.repos.propuestas_de_estructura_sql import (
    RepositorioPropuestasDeEstructuraSQL,
)
from obractrl.adapters.repos.prototipo_nodo_sql import RepositorioPrototipoNodoSQL
from obractrl.adapters.repos.prototipos_sql import RepositorioPrototiposSQL
from obractrl.adapters.repos.proyectos_sql import RepositorioProyectosSQL
from obractrl.adapters.repos.rastro_de_artefactos_sql import (
    RepositorioRastroDeArtefactosSQL,
)
from obractrl.adapters.repos.recintos_sql import RepositorioRecintosSQL
from obractrl.adapters.repos.red_de_muros_sql import RepositorioRedDeMurosSQL
from obractrl.adapters.repos.relleno_de_zona_sql import RepositorioRellenosDeZonaSQL
from obractrl.adapters.repos.reprogramaciones_sql import RepositorioReprogramacionesSQL
from obractrl.adapters.repos.revisiones_sql import RepositorioRevisionesSQL
from obractrl.adapters.repos.solicitud_cambio_sql import RepositorioSolicitudCambioSQL
from obractrl.adapters.repos.solicitud_en_plano_sql import RepositorioSolicitudEnPlanoSQL
from obractrl.adapters.repos.tipos_de_espacio_sql import RepositorioTiposDeEspacioSQL
from obractrl.adapters.repos.unidad_de_trabajo import UnidadDeTrabajoSQL
from obractrl.adapters.repos.unidades_sql import RepositorioUnidadesSQL
from obractrl.adapters.repos.usuarios_sql import RepositorioUsuariosSQL
from obractrl.adapters.repos.vanos_version_sql import RepositorioVanosVersionSQL
from obractrl.adapters.repos.version_concepto_sql import (
    RepositorioVersionesConceptoSQL,
)
from obractrl.adapters.repos.versiones_de_elemento_sql import (
    RepositorioVersionesDeElementoSQL,
)
from obractrl.adapters.repos.versiones_de_prototipo_sql import (
    RepositorioVersionesDePrototipoSQL,
)
from obractrl.adapters.repos.zapata_corrida_de_zona_sql import (
    RepositorioZapatasCorridasDeZonaSQL,
)
from obractrl.adapters.repos.zonas_de_losa_sql import RepositorioZonasDeLosaSQL
from obractrl.application.casos_uso.acabados_de_espacio import (
    GestionarAcabadosDeEspacio,
    MedidorDeAcabados,
    TomasDeAcabados,
)
from obractrl.application.casos_uso.aceptacion_de_partes import (
    AceptacionDeLasPartes,
    ConsultarAceptacionesDePartes,
    ConsultarDiferenciasDePartes,
)
from obractrl.application.casos_uso.alineacion_de_hojas import (
    GestionarAlineacionDeHojas,
)
from obractrl.application.casos_uso.ampliacion_de_obra import (
    DarDeAltaAmpliaciones,
    GestionarPrecioM2DeLaObra,
    GestionarPrecioM2DeLaOrganizacion,
)
from obractrl.application.casos_uso.aplicar_carga import (
    AplicadorAlmacen,
    AplicadorConceptosBase,
    AplicadorContratistas,
    AplicadorCPU,
    AplicadorCuadrillas,
    AplicadorDeCarga,
    AplicadorDePrototipos,
    AplicadorEtapasConstructivas,
    AplicadorFamilias,
    AplicadorIngenieriaLote,
    AplicadorManoObra,
    AplicadorMateriales,
    AplicadorNiveles,
    AplicadorPresupuesto,
    AplicadorProgramaBase,
    AplicadorPrototipos,
    AplicadorTrabajos,
    AplicadorUnidades,
)
from obractrl.application.casos_uso.aplicar_catalogo_mano_de_obra import (
    AplicadorCatalogoManoDeObra,
    AplicadorSemillaCuadrillas,
)
from obractrl.application.casos_uso.aplicar_zona_al_muro import AplicarZonaAlMuro
from obractrl.application.casos_uso.apoyo_de_hojas import GestionarApoyoDeHojas
from obractrl.application.casos_uso.apu_desde_elemento import ActualizarApuDesdeElemento
from obractrl.application.casos_uso.arbol import ArmarArbol
from obractrl.application.casos_uso.arbol_de_obra import ArbolDeObra
from obractrl.application.casos_uso.artefactos_generales import (
    ColocarArtefactos,
    GestionarArtefactos,
)
from obractrl.application.casos_uso.autorizacion_de_elementos import (
    AutorizarElementos,
)
from obractrl.application.casos_uso.autotrazo_de_instalaciones import (
    AutotrazoDeInstalaciones,
    GestionarOrigenesDeInstalacion,
)
from obractrl.application.casos_uso.calcular_cpu import (
    ExplotarConcepto,
    ObtenerCPU,
    PublicarVersionCPU,
)
from obractrl.application.casos_uso.cambio_de_unidad import CambioDeUnidad
from obractrl.application.casos_uso.capas_de_muro import (
    CapasDelMuro,
    GestionarCapasDeAcabado,
    PartidasDeCapa,
)
from obractrl.application.casos_uso.capturar_avance import CapturarAvance
from obractrl.application.casos_uso.cargar_boquillas import CargarBoquillas
from obractrl.application.casos_uso.carpinteria import (
    GestionarCancelesDeBano,
    GestionarDomos,
)
from obractrl.application.casos_uso.castillos_de_la_red import GestionarCastillosDeLaRed
from obractrl.application.casos_uso.catalogo_guia import CatalogoGuia
from obractrl.application.casos_uso.catalogos_de_artefacto import CatalogosDeArtefacto
from obractrl.application.casos_uso.cimentacion_de_red import GestionarCimentacionDeRed
from obractrl.application.casos_uso.cimiento_de_zona import GestionarCimientos
from obractrl.application.casos_uso.circuitos_de_la_hoja import CircuitosDeLaHoja
from obractrl.application.casos_uso.colocacion_de_muro import ColocarElementosDeMuro
from obractrl.application.casos_uso.comprobar_excedente import (
    ConsultarComprobaciones,
    DeclararPerdidaDeExcedente,
    ValidarExcedente,
)
from obractrl.application.casos_uso.conceptos_de_elemento import (
    GestionarConceptosDeElemento,
)
from obractrl.application.casos_uso.confirmar_avance import (
    ConfirmarAvance,
    ConsultarConfirmaciones,
)
from obractrl.application.casos_uso.consultar_insumos_programados import (
    ConsultarInsumosProgramados,
)
from obractrl.application.casos_uso.consultar_planeacion import (
    AsignarFrenteDeObra,
    ConsultarPlaneacion,
)
from obractrl.application.casos_uso.correcciones_de_catalogo import (
    GestionarCorreccionesDeCatalogo,
)
from obractrl.application.casos_uso.cotizacion_al_cliente import (
    ConsultarCotizaciones,
    CotizarLoModificado,
    ResponderCotizacion,
)
from obractrl.application.casos_uso.crear_obra_desde_catalogo_base import (
    ConsultarCatalogosBase,
    CrearObraDesdeCatalogoBase,
    CrearObraDesdeCero,
)
from obractrl.application.casos_uso.cuantificar import (
    AgregarHuecoATrazo,
    AprobarTrazo,
    CalibrarEscalaDePlano,
    ConsultarCuantificacion,
    ConsultarMatrices,
    ConversionDelEnlace,
    EliminarTrazo,
    FijarVistaDePlano,
    GestionarVanos,
    MatrizQueCuenta,
    QuitarHueco,
    ReemplazarEnlace,
    RegistrarNotaPlano,
    RegistrarPlano,
    RegistrarTrazoConEnlaces,
    TraerTrazoAOtraVersion,
    TransformarTrazos,
)
from obractrl.application.casos_uso.dar_de_alta_extra import DarDeAltaExtra
from obractrl.application.casos_uso.dejar_de_contar import (
    DejarDeContar,
    SalidasEnOtraPartida,
)
from obractrl.application.casos_uso.diseno_de_prototipo import (
    ConsultarDisenoDePrototipo,
    CrearDisenoDePrototipo,
    PublicarDisenoDePrototipo,
)
from obractrl.application.casos_uso.elementos import GestionarElementos
from obractrl.application.casos_uso.elementos_parametricos import (
    GestionarElementosParametricos,
)
from obractrl.application.casos_uso.enlaces_de_hoja import GestionarEnlacesDeHoja
from obractrl.application.casos_uso.escalera_de_zona import (
    GestionarEscaleras,
    GestionarPropuestasDeEscalera,
)
from obractrl.application.casos_uso.espacios import GestionarEspacios
from obractrl.application.casos_uso.espacios_prototipo import (
    GestionarEspaciosDePrototipo,
    HerenciaDeEspacios,
)
from obractrl.application.casos_uso.exportar_estimacion import (
    ArmarReporteDeEstimacion,
)
from obractrl.application.casos_uso.fachada_por_bandas import ConsultarFachadaPorBandas
from obractrl.application.casos_uso.flujo_de_conceptos_nuevos import (
    FlujoDeConceptosNuevos,
)
from obractrl.application.casos_uso.generar_obra_desde_prototipo import (
    GenerarObraDesdePrototipo,
    RevertirGeneracionDeObra,
)
from obractrl.application.casos_uso.gestionar_carga import (
    AprobarPendientesEnLote,
    ConsultarCarga,
    EjecutarCarga,
    EliminarCarga,
    ResolverPendiente,
    RevertirCarga,
    RevertirCargaEnCadena,
)
from obractrl.application.casos_uso.gestionar_catalogos import (
    CrearConcepto,
    CrearContratista,
    CrearCuadrilla,
    CrearFamilia,
    CrearInsumo,
    CrearUnidad,
    EliminarVersionDeCPU,
    EliminarVersionDeCuadrilla,
)
from obractrl.application.casos_uso.gestionar_cierre import (
    AutorizarCierre,
    RechazarCierre,
    SolicitarCierre,
    ValidarCierre,
)
from obractrl.application.casos_uso.gestionar_cierre_de_frente import (
    AprobarCierreDeFrente,
    ConsultarFrentesDeObra,
    RechazarCierreDeFrente,
    SolicitarCierreDeFrente,
    ValidarCierreDeFrente,
)
from obractrl.application.casos_uso.gestionar_cierre_de_obra import (
    AbrirCierreDeObra,
    ConsultarCierreDeObra,
    Participar,
)
from obractrl.application.casos_uso.gestionar_circuitos import GestionarCircuitos
from obractrl.application.casos_uso.gestionar_cohorte_ensamble import (
    DeclararCohorte,
    RetirarDeCohorte,
)
from obractrl.application.casos_uso.gestionar_control_cambio import (
    ResolverControlDeCambio,
    SolicitarControlDeCambio,
)
from obractrl.application.casos_uso.gestionar_desviaciones import (
    CapturarCausaDeDesviacion,
    ConsultarDesviaciones,
)
from obractrl.application.casos_uso.gestionar_ensamble import (
    ExplotarEnsamble,
    ExtraerEnsamble,
    GenerarDesdeEnsamble,
    ResolverPendientesDeGeneracion,
)
from obractrl.application.casos_uso.gestionar_estimacion import (
    ConsultarPorEstimar,
    EnviarEstimacion,
    GenerarEstimacion,
    ValidarEstimacion,
)
from obractrl.application.casos_uso.gestionar_evaluacion import (
    AgregarRespuestas,
    CrearEvaluacion,
)
from obractrl.application.casos_uso.gestionar_expediente import (
    AgregarDocumento,
    ArmarExpediente,
    ConsultarExpediente,
)
from obractrl.application.casos_uso.gestionar_incidencia import (
    AbrirIncidencia,
    CerrarIncidencia,
    ProgramarIncidencia,
    RechazarIncidencia,
    RegistrarEventoIncidencia,
)
from obractrl.application.casos_uso.gestionar_obra import (
    ActualizarObra,
    CrearObra,
    CrearObrasEnLote,
)
from obractrl.application.casos_uso.gestionar_organizacion import ReiniciarOrganizacion
from obractrl.application.casos_uso.gestionar_partes import (
    AgregarActividadNueva,
    CambiarEstadoDePartes,
    ConsultarAlertasDePartes,
    ConsultarArranque,
    ConsultarBitacoraDePartes,
    ConsultarCargaDePartes,
    ConsultarDesfaseDePartes,
    ConsultarModificaciones,
    ConsultarPartes,
    FijarCandadoDeAsignar,
    FijarDesfaseDePartes,
    FijarPlantasDeObra,
    FijarPlantasDePrototipo,
    MarcarParteIndependiente,
    ModificarActividad,
)
from obractrl.application.casos_uso.gestionar_programacion import (
    ComandoRecalcularRutaCritica,
    ConsultarArbolPrograma,
    ConsultarEdicionesDePrograma,
    ConsultarRutaCritica,
    CrearProgramaBase,
    EditarProgramacionActividad,
    IniciarObra,
    InstanciarProgramaObra,
    ProgramarNodoDelArbol,
    RecalcularRutaCritica,
    ReplicarProgramaEnObras,
)
from obractrl.application.casos_uso.gestionar_proyecto import (
    CrearCluster,
    CrearPrototipo,
    CrearProyecto,
    EditarNivelesYRecamaras,
)
from obractrl.application.casos_uso.gestionar_reprogramacion import (
    AplicarReprogramacion,
    ConsultarReprogramaciones,
    ObservarReprogramacion,
    ProponerReprogramacion,
    RechazarReprogramacion,
    RevisarReprogramacion,
    ValidarReprogramacion,
)
from obractrl.application.casos_uso.gestionar_solicitud_de_cambio import (
    ResolverSolicitudDeCambio,
    SolicitarCambioDeObra,
)
from obractrl.application.casos_uso.gestionar_usuarios import (
    ActualizarUsuario,
    AsignarAlcance,
    CrearUsuario,
    ResetearContrasena,
)
from obractrl.application.casos_uso.ingenieria_de_solicitud import (
    CalcularIngenieriaDeSolicitud,
    ConsultarIngenieriaDeSolicitud,
    FijarProveedorDeInsumo,
    RecalcularIngenieriaDeSolicitud,
)
from obractrl.application.casos_uso.instalacion_electrica_de_zona import (
    GestionarInstalacionesElectricas,
    GestionarPropuestasDeInstalacionElectrica,
)
from obractrl.application.casos_uso.instalacion_gas_de_zona import (
    GestionarInstalacionesDeGas,
    GestionarPropuestasDeInstalacionDeGas,
)
from obractrl.application.casos_uso.instalacion_hidrosanitaria_de_zona import (
    GestionarInstalacionesHidrosanitarias,
    GestionarPropuestasDeInstalacion,
    TomasDeInstalaciones,
)
from obractrl.application.casos_uso.insumos_de_elemento import (
    GestionarInsumosDeElemento,
)
from obractrl.application.casos_uso.laminas import ArmarLaminas
from obractrl.application.casos_uso.lecturas_de_muebles import (
    OrigenesConMemoria,
    ZonasConMemoria,
)
from obractrl.application.casos_uso.mamposteria_del_muro import MamposteriaDelMuro
from obractrl.application.casos_uso.matrices_de_concepto import (
    GestionarMatricesDeConcepto,
)
from obractrl.application.casos_uso.matriz_de_losa import GestionarMatrizDeLosa
from obractrl.application.casos_uso.mediciones import GestionarMediciones
from obractrl.application.casos_uso.medir_capas import MedidorDeCapas
from obractrl.application.casos_uso.muebles_de_instalacion import (
    CargarMuebles,
    GestionarJuegos,
)
from obractrl.application.casos_uso.muro_de_concreto_de_zona import (
    GestionarMurosDeConcreto,
    GestionarPropuestasDeMuroDeConcreto,
)
from obractrl.application.casos_uso.niveles_de_obra import GestionarNivelesDeObra
from obractrl.application.casos_uso.niveles_de_piso_a_techo import (
    GestionarNivelesDePisoATecho,
)
from obractrl.application.casos_uso.notificar_estimacion import (
    NotificarEstimacionValidada,
)
from obractrl.application.casos_uso.notificar_partes import NotificarPartes
from obractrl.application.casos_uso.notificar_precios import NotificarPrecios
from obractrl.application.casos_uso.notificar_reprogramacion import (
    NotificarReprogramacion,
)
from obractrl.application.casos_uso.notificar_solicitud_de_cambio import (
    NotificarSolicitudDeCambio,
)
from obractrl.application.casos_uso.parametrico import (
    GestionarDrivers,
    GestionarNumeroDeNivel,
    LeerCapasDeLaObra,
)
from obractrl.application.casos_uso.plantillas_de_muro import GestionarPlantillasDeMuro
from obractrl.application.casos_uso.preparar_obra_nueva import PrepararObraNueva
from obractrl.application.casos_uso.propuestas import (
    AceptarPropuestas,
    ProponerTrazos,
    RechazarPropuestas,
)
from obractrl.application.casos_uso.propuestas_de_baston import (
    GestionarPropuestasDeBaston,
)
from obractrl.application.casos_uso.propuestas_de_estructura import (
    GestionarPropuestasDeEstructura,
)
from obractrl.application.casos_uso.propuestas_de_losa import GestionarPropuestasDeLosa
from obractrl.application.casos_uso.propuestas_de_sillar import (
    GestionarPropuestasDeSillar,
)
from obractrl.application.casos_uso.propuestas_de_tabique import (
    GestionarPropuestasDeTabique,
)
from obractrl.application.casos_uso.rastro_de_artefactos import RastroDeArtefactos
from obractrl.application.casos_uso.recintos import GestionarRecintos, SincronizarRecintos
from obractrl.application.casos_uso.recorridos_de_muebles import (
    LectorDeMuebles,
    RecorridosDeMuebles,
)
from obractrl.application.casos_uso.red_de_muros import GestionarRedDeMuros
from obractrl.application.casos_uso.registrar_revision_fisica import (
    RegistrarRevisionFisica,
)
from obractrl.application.casos_uso.registrar_salida_almacen import RegistrarSalidaAlmacen
from obractrl.application.casos_uso.relleno_de_zona import (
    GestionarPropuestasDeRelleno,
    GestionarRellenos,
)
from obractrl.application.casos_uso.semilla_de_confinado import CargarSemillaDeConfinado
from obractrl.application.casos_uso.solicitud_en_plano import (
    ActualizarBorradorDeSolicitud,
    ConsultarSolicitudEnPlano,
    DescartarBorradorDeSolicitud,
    EnviarBorradorDeSolicitud,
    MarcarEnSolicitud,
    QuitarMarcaDeSolicitud,
)
from obractrl.application.casos_uso.subzonas_de_espacio import GestionarSubzonasDeEspacio
from obractrl.application.casos_uso.tasa_de_ensamble import ProponerTasa, PublicarTasa
from obractrl.application.casos_uso.tipos_de_espacio import GestionarTiposDeEspacio
from obractrl.application.casos_uso.tomas_de_cadenas_de_desplante import (
    TomasDeCadenasDeDesplante,
)
from obractrl.application.casos_uso.tomas_de_carpinteria import TomasDeCarpinteria
from obractrl.application.casos_uso.tomas_de_cimientos import TomasDeCimientos
from obractrl.application.casos_uso.tomas_de_elemento import SincronizarTomas
from obractrl.application.casos_uso.tomas_de_escaleras import TomasDeEscaleras
from obractrl.application.casos_uso.tomas_de_losas import TomasDeLosas
from obractrl.application.casos_uso.tomas_de_rellenos import TomasDeRellenos
from obractrl.application.casos_uso.usos_de_losa import RecalculadorDeUsosDeLosa
from obractrl.application.casos_uso.valuacion_de_partes import (
    ConsultarValuacion,
    RedisenarParte,
)
from obractrl.application.casos_uso.versiones_de_prototipo import (
    GestionarVersionesDePrototipo,
    VersionDeLaObra,
)
from obractrl.application.casos_uso.zapata_corrida_de_zona import (
    GestionarPropuestasDeZapataCorrida,
    GestionarZapatasCorridas,
)
from obractrl.application.casos_uso.zonas_de_losa import GestionarZonasDeLosa
from obractrl.application.eventos import (
    ActividadCerrada,
    BusEnProceso,
    EstimacionValidada,
    IncidenciaDetiene,
    PartesCambiaronDeEstado,
    PrecioDevuelto,
    PrecioPorAutorizar,
    PreciosPedidos,
    PreciosResueltos,
    ReprogramacionAplicada,
    ReprogramacionObservada,
    SolicitudDeCambioEnviada,
    SolicitudDeCambioResuelta,
)
from obractrl.domain.shared.diccionario import Rol, TipoCarga, TipoConcepto, TipoInsumo
from obractrl.infrastructure.auth.supabase_admin import AdminDeSupabase
from obractrl.infrastructure.db.sesion import sesion_con_rls
from obractrl.infrastructure.jobs.cola import ColaDeTrabajos
from obractrl.infrastructure.notificaciones.expo import ClienteExpoPush
from obractrl.infrastructure.notificaciones.resend import ClienteResend
from obractrl.infrastructure.tiempo_real.canal import canal_de_avisos

__all__ = [
    "AVISA_PRECIOS",
    "AbrirCierreDeObraDep",
    "AbrirIncidenciaDep",
    "AceptarPropuestasDep",
    "ActualizarApuDesdeElementoDep",
    "ActualizarObraDep",
    "ActualizarUsuarioDep",
    "AgregarActividadNuevaDep",
    "AgregarDocumentoDep",
    "AgregarHuecoDep",
    "AgregarRespuestasDep",
    "AplicarReprogramacionDep",
    "AplicarZonaAlMuroDep",
    "AprobarCierreDeFrenteDep",
    "AprobarPendientesEnLoteDep",
    "AprobarTrazoDep",
    "ArbolDeObraDep",
    "ArmarArbolDep",
    "ArmarExpedienteDep",
    "ArmarLaminasDep",
    "ArmarReporteDeEstimacionDep",
    "AsignarAlcanceDep",
    "AsignarFrenteDeObraDep",
    "AutorizarCierreDep",
    "AutorizarElementosDep",
    "AutotrazoDeInstalacionesDep",
    "CalibrarEscalaDePlanoDep",
    "CambiarEstadoDePartesDep",
    "CambioDeUnidadDep",
    "CapasDelMuroDep",
    "CapturarAvanceDep",
    "CapturarCausaDeDesviacionDep",
    "CargarSemillaDeConfinadoDep",
    "CatalogoGuiaDep",
    "CatalogosDeArtefactoDep",
    "CerrarIncidenciaDep",
    "ColaDeTrabajosDep",
    "ColocarElementosDeMuroDep",
    "ConfirmarAvanceDep",
    "ConsultarAceptacionesDePartesDep",
    "ConsultarAlertasDePartesDep",
    "ConsultarArbolProgramaDep",
    "ConsultarArranqueDep",
    "ConsultarBitacoraDePartesDep",
    "ConsultarCargaDePartesDep",
    "ConsultarCargaDep",
    "ConsultarCatalogosBaseDep",
    "ConsultarCierreDeObraDep",
    "ConsultarComprobacionesDep",
    "ConsultarConfirmacionesDep",
    "ConsultarCotizacionesDep",
    "ConsultarCuantificacionDep",
    "ConsultarDesfaseDePartesDep",
    "ConsultarDesviacionesDep",
    "ConsultarDiferenciasDePartesDep",
    "ConsultarDisenoDePrototipoDep",
    "ConsultarEdicionesDeProgramaDep",
    "ConsultarExpedienteDep",
    "ConsultarFachadaPorBandasDep",
    "ConsultarFrentesDeObraDep",
    "ConsultarIngenieriaDep",
    "ConsultarInsumosProgramadosDep",
    "ConsultarMatricesDep",
    "ConsultarModificacionesDep",
    "ConsultarPartesDep",
    "ConsultarPlaneacionDep",
    "ConsultarPorEstimarDep",
    "ConsultarReprogramacionesDep",
    "ConsultarRutaCriticaDep",
    "ConsultarValuacionDep",
    "ConversionDelEnlaceDep",
    "CotizarLoModificadoDep",
    "CrearClusterDep",
    "CrearConceptoDep",
    "CrearContratistaDep",
    "CrearCuadrillaDep",
    "CrearDisenoDePrototipoDep",
    "CrearEvaluacionDep",
    "CrearFamiliaDep",
    "CrearInsumoDep",
    "CrearObraDep",
    "CrearObraDesdeCatalogoBaseDep",
    "CrearObraDesdeCeroDep",
    "CrearObrasEnLoteDep",
    "CrearProgramaBaseDep",
    "CrearPrototipoDep",
    "CrearProyectoDep",
    "CrearUnidadDep",
    "CrearUsuarioDep",
    "DarDeAltaExtraDep",
    "DeclararCohorteDep",
    "DeclararPerdidaDeExcedenteDep",
    "DriversDeObraDep",
    "EditarNivelesYRecamarasDep",
    "EditarProgramacionActividadDep",
    "EliminarCargaDep",
    "EliminarTrazoDep",
    "EliminarVersionDeCPUDep",
    "EliminarVersionDeCuadrillaDep",
    "EnviarEstimacionDep",
    "ExplotarConceptoDep",
    "ExplotarEnsambleDep",
    "ExtraerEnsambleDep",
    "FabricaDeCargasDep",
    "FijarCandadoDeAsignarDep",
    "FijarDesfaseDePartesDep",
    "FijarPlantasDeObraDep",
    "FijarPlantasDePrototipoDep",
    "FijarProveedorDeInsumoDep",
    "FijarVistaDePlanoDep",
    "FlujoDeConceptosNuevosDep",
    "GenerarDesdeEnsambleDep",
    "GenerarEstimacionDep",
    "GenerarObraDesdePrototipoDep",
    "GestionarAcabadosDeEspacioDep",
    "GestionarAlineacionDeHojasDep",
    "GestionarApoyoDeHojasDep",
    "GestionarCancelesDeBanoDep",
    "GestionarCapasDeAcabadoDep",
    "GestionarCastillosDeLaRedDep",
    "GestionarCimentacionDeRedDep",
    "GestionarCimientosDep",
    "GestionarCircuitosDep",
    "GestionarConceptosDeElementoDep",
    "GestionarCorreccionesDeCatalogoDep",
    "GestionarDomosDep",
    "GestionarDriversDep",
    "GestionarElementosDep",
    "GestionarElementosParametricosDep",
    "GestionarEnlacesDeHojaDep",
    "GestionarEscalerasDep",
    "GestionarEspaciosDePrototipoDep",
    "GestionarEspaciosDep",
    "GestionarInstalacionesDeGasDep",
    "GestionarInstalacionesElectricasDep",
    "GestionarInstalacionesHidrosanitariasDep",
    "GestionarInsumosDeElementoDep",
    "GestionarMatricesDeConceptoDep",
    "GestionarMatrizDeLosaDep",
    "GestionarMedicionesDep",
    "GestionarMurosDeConcretoDep",
    "GestionarNivelesDeObraDep",
    "GestionarNivelesDePisoATechoDep",
    "GestionarNumeroDeNivelDep",
    "GestionarOrigenesDeInstalacionDep",
    "GestionarPlantillasDeMuroDep",
    "GestionarPropuestasDeBastonDep",
    "GestionarPropuestasDeEscaleraDep",
    "GestionarPropuestasDeEstructuraDep",
    "GestionarPropuestasDeInstalacionDeGasDep",
    "GestionarPropuestasDeInstalacionDep",
    "GestionarPropuestasDeInstalacionElectricaDep",
    "GestionarPropuestasDeLosaDep",
    "GestionarPropuestasDeMuroDeConcretoDep",
    "GestionarPropuestasDeRellenoDep",
    "GestionarPropuestasDeSillarDep",
    "GestionarPropuestasDeTabiqueDep",
    "GestionarPropuestasDeZapataCorridaDep",
    "GestionarRecintosDep",
    "GestionarRedDeMurosDep",
    "GestionarRellenosDep",
    "GestionarSubzonasDeEspacioDep",
    "GestionarTiposDeEspacioDep",
    "GestionarVanosDep",
    "GestionarVersionesDePrototipoDep",
    "GestionarZapatasCorridasDep",
    "GestionarZonasDeLosaDep",
    "HerenciaDeEspaciosDep",
    "IniciarObraDep",
    "InstanciarProgramaObraDep",
    "LeerCapasDeLaObraDep",
    "MarcarParteIndependienteDep",
    "MatrizQueCuentaDep",
    "ModificarActividadDep",
    "ObservarReprogramacionDep",
    "ObtenerCPUDep",
    "ParticiparEnCierreDep",
    "PartidasDeCapaDep",
    "PrecioM2DeLaObraDep",
    "PrecioM2DeLaOrganizacionDep",
    "PrepararObraNuevaDep",
    "ProgramarIncidenciaDep",
    "ProgramarNodoDelArbolDep",
    "ProponerReprogramacionDep",
    "ProponerTasaDep",
    "ProponerTrazosDep",
    "PublicarDisenoDePrototipoDep",
    "PublicarTasaDep",
    "PublicarVersionCPUDep",
    "QuitarHuecoDep",
    "RecalcularIngenieriaDep",
    "RecalcularRutaCriticaDep",
    "RechazarCierreDeFrenteDep",
    "RechazarCierreDep",
    "RechazarIncidenciaDep",
    "RechazarPropuestasDep",
    "RechazarReprogramacionDep",
    "RedisenarParteDep",
    "ReemplazarEnlaceDep",
    "RegistrarEventoIncidenciaDep",
    "RegistrarNotaPlanoDep",
    "RegistrarPlanoDep",
    "RegistrarRevisionFisicaDep",
    "RegistrarSalidaAlmacenDep",
    "RegistrarTrazoConEnlacesDep",
    "ReiniciarOrganizacionDep",
    "ReplicarProgramaEnObrasDep",
    "ResetearContrasenaDep",
    "ResolverPendienteDep",
    "ResolverPendientesDeGeneracionDep",
    "ResponderCotizacionDep",
    "RetirarDeCohorteDep",
    "RevertirCargaDep",
    "RevertirCargaEnCadenaDep",
    "RevertirGeneracionDeObraDep",
    "RevisarReprogramacionDep",
    "SalidasEnOtraPartidaDep",
    "SolicitarCierreDeFrenteDep",
    "SolicitarCierreDep",
    "TraerTrazoDep",
    "TransformarTrazosDep",
    "ValidarCierreDeFrenteDep",
    "ValidarCierreDep",
    "ValidarEstimacionDep",
    "ValidarExcedenteDep",
    "ValidarReprogramacionDep",
    "VersionDeLaObraDep",
]


def obtener_capturar_avance(sesion: SesionRLS) -> CapturarAvance:
    return CapturarAvance(
        actividades=RepositorioActividadesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        cierres_de_frente=RepositorioCierresDeFrenteSQL(sesion),
    )


CapturarAvanceDep = Annotated[CapturarAvance, Depends(obtener_capturar_avance)]


def obtener_solicitar_cierre(sesion: SesionRLS) -> SolicitarCierre:
    return SolicitarCierre(
        actividades=RepositorioActividadesSQL(sesion),
        cierres=RepositorioCierresSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_autorizar_cierre(sesion: SesionRLS) -> AutorizarCierre:
    return AutorizarCierre(
        cierres=RepositorioCierresSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_validar_cierre(sesion: SesionRLS, ctx: ContextoActual) -> ValidarCierre:
    """Validar un cierre publica `ActividadCerrada` (§11.3 C.4).

    El **borde** es quien decide que ese evento recalcula el CPM: el caso de
    uso de cierres no conoce el de programación, y viceversa (§11.1). Cambiar
    el transporte a Arq es sustituir el bus aquí, sin tocar ningún caso de uso.
    """
    return ValidarCierre(
        actividades=RepositorioActividadesSQL(sesion),
        cierres=RepositorioCierresSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        eventos=_bus_de_cierre(sesion, ctx),
    )


def _bus_de_cierre(sesion: SesionRLS, ctx: ContextoActual) -> BusEnProceso:
    """`ActividadCerrada` → recalcular la ruta crítica de su obra (§11.1) y
    anunciarlo en vivo (§11.2)."""
    recalcular = obtener_recalcular_ruta_critica(sesion)

    async def _recalcular_cpm(evento: ActividadCerrada) -> None:
        await recalcular.ejecutar(
            ComandoRecalcularRutaCritica(obra_id=evento.obra_id)
        )

    bus = BusEnProceso()
    bus.suscribir(ActividadCerrada, _recalcular_cpm)
    return suscribir_avisos(bus, ctx=ctx, canal=canal_de_avisos)


def obtener_rechazar_cierre(sesion: SesionRLS) -> RechazarCierre:
    return RechazarCierre(
        actividades=RepositorioActividadesSQL(sesion),
        cierres=RepositorioCierresSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


SolicitarCierreDep = Annotated[SolicitarCierre, Depends(obtener_solicitar_cierre)]
AutorizarCierreDep = Annotated[AutorizarCierre, Depends(obtener_autorizar_cierre)]
ValidarCierreDep = Annotated[ValidarCierre, Depends(obtener_validar_cierre)]
RechazarCierreDep = Annotated[RechazarCierre, Depends(obtener_rechazar_cierre)]


def obtener_generar_estimacion(sesion: SesionRLS) -> GenerarEstimacion:
    return GenerarEstimacion(
        estimaciones=RepositorioEstimacionesSQL(sesion),
        calendario=RepositorioCalendarioSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_consultar_por_estimar(sesion: SesionRLS) -> ConsultarPorEstimar:
    return ConsultarPorEstimar(
        estimaciones=RepositorioEstimacionesSQL(sesion),
        calendario=RepositorioCalendarioSQL(sesion),
    )


def obtener_enviar_estimacion(sesion: SesionRLS) -> EnviarEstimacion:
    return EnviarEstimacion(
        estimaciones=RepositorioEstimacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def _bus_de_estimacion(sesion: SesionRLS, ctx: ContextoActual) -> BusEnProceso:
    """`EstimacionValidada` → notificar por Resend (§11.1, §11.3 E.5).

    Mismo cableado que `_bus_de_cierre` y `_bus_de_incidencia`: el borde
    decide qué reacciona al evento; el caso de uso de estimación no conoce a
    Resend ni al de notificación (§11.1).

    El **bloqueo del periodo** —el otro efecto que el §11.1 nombra en la misma
    línea— no está aquí: lo escribe `ValidarEstimacion` dentro de su
    transacción, porque el bus descarta los fallos de sus manejadores y un
    candado que se pierde deja cobrar dos veces la misma semana (ver el
    docstring de `IncidenciaDetiene` en `application/eventos.py`).
    """
    notificar = NotificarEstimacionValidada(
        estimaciones=RepositorioEstimacionesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        usuarios=RepositorioUsuariosSQL(sesion),
        correo=ClienteResend(),
        # Los dos canales del §12.2. Ninguno depende del otro: sin Expo
        # configurado, `ClienteExpoPush` registra y devuelve 0, y el correo
        # sale igual.
        push=ClienteExpoPush(),
    )

    async def _notificar(evento: EstimacionValidada) -> None:
        await notificar.ejecutar(evento)

    bus = BusEnProceso()
    bus.suscribir(EstimacionValidada, _notificar)
    return suscribir_avisos(bus, ctx=ctx, canal=canal_de_avisos)


def obtener_validar_estimacion(
    sesion: SesionRLS, ctx: ContextoActual
) -> ValidarEstimacion:
    return ValidarEstimacion(
        estimaciones=RepositorioEstimacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        eventos=_bus_de_estimacion(sesion, ctx),
    )


def obtener_armar_reporte_estimacion(sesion: SesionRLS) -> ArmarReporteDeEstimacion:
    return ArmarReporteDeEstimacion(
        estimaciones=RepositorioEstimacionesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
    )


GenerarEstimacionDep = Annotated[GenerarEstimacion, Depends(obtener_generar_estimacion)]
ConsultarPorEstimarDep = Annotated[
    ConsultarPorEstimar, Depends(obtener_consultar_por_estimar)
]
EnviarEstimacionDep = Annotated[EnviarEstimacion, Depends(obtener_enviar_estimacion)]
ValidarEstimacionDep = Annotated[ValidarEstimacion, Depends(obtener_validar_estimacion)]
ArmarReporteDeEstimacionDep = Annotated[
    ArmarReporteDeEstimacion, Depends(obtener_armar_reporte_estimacion)
]


def obtener_registrar_salida_almacen(sesion: SesionRLS) -> RegistrarSalidaAlmacen:
    return RegistrarSalidaAlmacen(
        materiales=RepositorioMaterialesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


RegistrarSalidaAlmacenDep = Annotated[
    RegistrarSalidaAlmacen, Depends(obtener_registrar_salida_almacen)
]


def _bus_de_incidencia(sesion: SesionRLS, ctx: ContextoActual) -> BusEnProceso:
    """`IncidenciaDetiene` → recalcular la ruta crítica de su obra (§11.3 F.5).

    Mismo cableado que `_bus_de_cierre`, y por la misma razón: el flujo de
    incidencias no conoce el de programación ni al revés (§11.1). Bloquear o
    desbloquear la actividad ya lo hizo el caso de uso dentro de su
    transacción, por el puerto `RepositorioActividades`; lo que falta después
    del commit es replanear el cronograma contra ese bloqueo —el "recalcular
    CPM (desfase)" del §11.3 F.5—, y eso es idempotente, así que da igual que
    el disparador sea el alta, el cierre o el rechazo.
    """
    recalcular = obtener_recalcular_ruta_critica(sesion)

    async def _recalcular_cpm(evento: IncidenciaDetiene) -> None:
        await recalcular.ejecutar(ComandoRecalcularRutaCritica(obra_id=evento.obra_id))

    bus = BusEnProceso()
    bus.suscribir(IncidenciaDetiene, _recalcular_cpm)
    return suscribir_avisos(bus, ctx=ctx, canal=canal_de_avisos)


def obtener_abrir_incidencia(
    sesion: SesionRLS, ctx: ContextoActual
) -> AbrirIncidencia:
    return AbrirIncidencia(
        actividades=RepositorioActividadesSQL(sesion),
        incidencias=RepositorioIncidenciasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        eventos=_bus_de_incidencia(sesion, ctx),
    )


def obtener_programar_incidencia(sesion: SesionRLS) -> ProgramarIncidencia:
    return ProgramarIncidencia(
        incidencias=RepositorioIncidenciasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_registrar_evento_incidencia(sesion: SesionRLS) -> RegistrarEventoIncidencia:
    return RegistrarEventoIncidencia(
        incidencias=RepositorioIncidenciasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_cerrar_incidencia(
    sesion: SesionRLS, ctx: ContextoActual
) -> CerrarIncidencia:
    return CerrarIncidencia(
        actividades=RepositorioActividadesSQL(sesion),
        incidencias=RepositorioIncidenciasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        eventos=_bus_de_incidencia(sesion, ctx),
    )


def obtener_rechazar_incidencia(
    sesion: SesionRLS, ctx: ContextoActual
) -> RechazarIncidencia:
    return RechazarIncidencia(
        actividades=RepositorioActividadesSQL(sesion),
        incidencias=RepositorioIncidenciasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        eventos=_bus_de_incidencia(sesion, ctx),
    )


AbrirIncidenciaDep = Annotated[AbrirIncidencia, Depends(obtener_abrir_incidencia)]
ProgramarIncidenciaDep = Annotated[
    ProgramarIncidencia, Depends(obtener_programar_incidencia)
]
RegistrarEventoIncidenciaDep = Annotated[
    RegistrarEventoIncidencia, Depends(obtener_registrar_evento_incidencia)
]
CerrarIncidenciaDep = Annotated[CerrarIncidencia, Depends(obtener_cerrar_incidencia)]
RechazarIncidenciaDep = Annotated[
    RechazarIncidencia, Depends(obtener_rechazar_incidencia)
]


def obtener_crear_evaluacion(sesion: SesionRLS) -> CrearEvaluacion:
    return CrearEvaluacion(
        evaluaciones=RepositorioEvaluacionesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_agregar_respuestas(sesion: SesionRLS) -> AgregarRespuestas:
    return AgregarRespuestas(
        evaluaciones=RepositorioEvaluacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


CrearEvaluacionDep = Annotated[CrearEvaluacion, Depends(obtener_crear_evaluacion)]
AgregarRespuestasDep = Annotated[AgregarRespuestas, Depends(obtener_agregar_respuestas)]


def obtener_registrar_revision_fisica(sesion: SesionRLS) -> RegistrarRevisionFisica:
    return RegistrarRevisionFisica(
        revisiones=RepositorioRevisionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


RegistrarRevisionFisicaDep = Annotated[
    RegistrarRevisionFisica, Depends(obtener_registrar_revision_fisica)
]


# --- Expediente (§7.9, §11.2) --------------------------------------------


def obtener_agregar_documento(sesion: SesionRLS) -> AgregarDocumento:
    return AgregarDocumento(
        expediente=RepositorioExpedienteSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_consultar_expediente(sesion: SesionRLS) -> ConsultarExpediente:
    return ConsultarExpediente(expediente=RepositorioExpedienteSQL(sesion))


def obtener_armar_expediente(sesion: SesionRLS) -> ArmarExpediente:
    """La vista agregada cruza cuatro contextos y cada uno entra por **su**
    repositorio: aquí se ve que ninguno lee las tablas de otro (§11.1)."""
    return ArmarExpediente(
        expediente=RepositorioExpedienteSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        cierres=RepositorioCierresSQL(sesion),
        estimaciones=RepositorioEstimacionesSQL(sesion),
        revisiones=RepositorioRevisionesSQL(sesion),
        incidencias=RepositorioIncidenciasSQL(sesion),
    )


AgregarDocumentoDep = Annotated[AgregarDocumento, Depends(obtener_agregar_documento)]
ConsultarExpedienteDep = Annotated[
    ConsultarExpediente, Depends(obtener_consultar_expediente)
]
ArmarExpedienteDep = Annotated[ArmarExpediente, Depends(obtener_armar_expediente)]


# --- Cuantificador (cerebro MODELO.md §1b, migración 0057) --------------


def obtener_consultar_cuantificacion(sesion: SesionRLS) -> ConsultarCuantificacion:
    return ConsultarCuantificacion(
        planos=RepositorioPlanosSQL(sesion),
        trazos=RepositorioTrazosSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        notas=RepositorioNotasPlanoSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
        circuitos=RepositorioCircuitosElectricosSQL(sesion),
    )


def obtener_consultar_matrices(sesion: SesionRLS) -> ConsultarMatrices:
    return ConsultarMatrices(matrices=RepositorioMatricesSQL(sesion))


def obtener_registrar_plano(sesion: SesionRLS) -> RegistrarPlano:
    return RegistrarPlano(
        planos=RepositorioPlanosSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_registrar_trazo_con_enlaces(sesion: SesionRLS, ctx: ContextoActual) -> RegistrarTrazoConEnlaces:
    return RegistrarTrazoConEnlaces(
        planos=RepositorioPlanosSQL(sesion),
        mediciones=RepositorioMedicionesSQL(sesion),
        trazos=RepositorioTrazosSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        desviaciones=RepositorioDesviacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
        tramos_de_zona=GestionarZonasDeLosa(
            zonas=RepositorioZonasDeLosaSQL(sesion), trazos=RepositorioTrazosSQL(sesion), uow=UnidadDeTrabajoSQL(sesion)
        ).tramos_del_muro_nuevo,
        mamposteria=_mamposteria_del_muro(sesion),
        tomas=_sincronizador_de_tomas(sesion),
        red=_red_de_muros(sesion, ctx),
    )


def obtener_agregar_hueco(sesion: SesionRLS, ctx: ContextoActual) -> AgregarHuecoATrazo:
    return AgregarHuecoATrazo(
        trazos=RepositorioTrazosSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        desviaciones=RepositorioDesviacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
        tomas=_sincronizador_de_tomas(sesion),
    )


def _medidor_de_capas(sesion: SesionRLS) -> MedidorDeCapas:
    return MedidorDeCapas(
        repo=RepositorioCapasDeMuroSQL(sesion), zonas=RepositorioZonasDeLosaSQL(sesion), trazos=RepositorioTrazosSQL(sesion),
        parametrico=RepositorioParametricoSQL(sesion), niveles=RepositorioNivelesDePisoATechoSQL(sesion), espacios=RepositorioAcabadosDeEspacioSQL(sesion),
    )


def _medidor_de_acabados(sesion: SesionRLS) -> MedidorDeAcabados:
    """Mide los acabados de los espacios (0188): lo que el dominio pide de las caras de muro, el área y las subzonas."""
    return MedidorDeAcabados(
        repo=RepositorioAcabadosDeEspacioSQL(sesion), trazos=RepositorioTrazosSQL(sesion), parametrico=RepositorioParametricoSQL(sesion),
        capas_de_muro=_medidor_de_capas(sesion),
    )


def _sincronizador_de_tomas(sesion: SesionRLS, elementos: RepositorioElementosParametricosSQL | None = None) -> SincronizarTomas:
    """Lo que un concepto toma de lo colocado en el plano: los elementos trazados y los castillos de las plantillas de muro (Ola 4C)."""
    return SincronizarTomas(
        elementos=elementos if elementos is not None else RepositorioElementosParametricosSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
        artefactos=RepositorioArtefactosGeneralesSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        desviaciones=RepositorioDesviacionesSQL(sesion),
        parametrico=RepositorioParametricoSQL(sesion),
        trazos=RepositorioTrazosSQL(sesion),
        losas=TomasDeLosas(zonas=RepositorioZonasDeLosaSQL(sesion), matriz=_matriz_de_losa(sesion)),
        rellenos=TomasDeRellenos(zonas=RepositorioZonasDeLosaSQL(sesion), rellenos=_relleno_de_zona(sesion)),
        escaleras=TomasDeEscaleras(zonas=RepositorioZonasDeLosaSQL(sesion), escaleras=_escalera_de_zona(sesion)),
        cimientos=TomasDeCimientos(zonas=RepositorioZonasDeLosaSQL(sesion), cimientos=_cimiento_de_zona(sesion)),
        muros_de_concreto=TomasDeCimientos(zonas=RepositorioZonasDeLosaSQL(sesion), cimientos=_muro_de_concreto_de_zona(sesion)),
        zapatas_corridas=TomasDeCimientos(zonas=RepositorioZonasDeLosaSQL(sesion), cimientos=_zapata_corrida_de_zona(sesion)),
        instalaciones=TomasDeInstalaciones(zonas=RepositorioZonasDeLosaSQL(sesion), instalaciones=_instalacion_hidrosanitaria_de_zona(sesion)),
        instalaciones_electricas=TomasDeInstalaciones(zonas=RepositorioZonasDeLosaSQL(sesion), instalaciones=_instalacion_electrica_de_zona(sesion)),
        instalaciones_de_gas=TomasDeInstalaciones(zonas=RepositorioZonasDeLosaSQL(sesion), instalaciones=_instalacion_de_gas_de_zona(sesion)),
        castillos_de_la_red=RepositorioCastillosDeRedSQL(sesion),
        red=RepositorioRedDeMurosSQL(sesion),
        cadenas_de_desplante=TomasDeCadenasDeDesplante(cimentacion=RepositorioCimentacionDeRedSQL(sesion), parametrico=RepositorioParametricoSQL(sesion)),
        carpinteria=TomasDeCarpinteria(carpinteria=RepositorioCarpinteriaSQL(sesion), parametrico=RepositorioParametricoSQL(sesion)),
        acabados=TomasDeAcabados(medidor=_medidor_de_acabados(sesion)),
        capas_de_muro=_medidor_de_capas(sesion),
    )


def obtener_rastro_de_artefactos(sesion: SesionRLS) -> RastroDeArtefactos:
    """Solo lee: las mismas piezas con que se escriben las cantidades, puestas a explicar (no se le da unidad de trabajo)."""
    return RastroDeArtefactos(
        tomas=_sincronizador_de_tomas(sesion),
        matrices=RepositorioMatricesSQL(sesion),
        elementos=RepositorioElementosParametricosSQL(sesion),
        trazos=RepositorioTrazosSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        castillos_de_la_red=RepositorioCastillosDeRedSQL(sesion),
        mamposteria=_mamposteria_del_muro(sesion),
        rastro=RepositorioRastroDeArtefactosSQL(sesion),
        planos=RepositorioPlanosSQL(sesion),
        parametrico=RepositorioParametricoSQL(sesion),
        tramos_de_zona=GestionarZonasDeLosa(
            zonas=RepositorioZonasDeLosaSQL(sesion), trazos=RepositorioTrazosSQL(sesion), uow=UnidadDeTrabajoSQL(sesion)
        ).tramos_del_muro_nuevo,
    )


def obtener_gestionar_vanos(sesion: SesionRLS, ctx: ContextoActual) -> GestionarVanos:
    return GestionarVanos(
        trazos=RepositorioTrazosSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        desviaciones=RepositorioDesviacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
        tomas=_sincronizador_de_tomas(sesion),
        elementos=RepositorioElementosParametricosSQL(sesion),
        red=_red_de_muros(sesion, ctx),
        artefactos=obtener_colocar_artefactos(sesion),
    )


def obtener_colocar_elementos_de_muro(sesion: SesionRLS, ctx: ContextoActual) -> ColocarElementosDeMuro:
    return ColocarElementosDeMuro(
        trazos=RepositorioTrazosSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        desviaciones=RepositorioDesviacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
        tomas=_sincronizador_de_tomas(sesion),
        elementos=RepositorioElementosParametricosSQL(sesion),
        parametrico=RepositorioParametricoSQL(sesion),
        plantillas=RepositorioPlantillasDeMuroSQL(sesion),
        red=_red_de_muros(sesion, ctx),
        aplicar=obtener_aplicar_zona_al_muro(sesion, ctx),
        capas=RepositorioCapasDeMuroSQL(sesion),
    )


def obtener_matriz_que_cuenta(sesion: SesionRLS, ctx: ContextoActual) -> MatrizQueCuenta:
    return MatrizQueCuenta(
        trazos=RepositorioTrazosSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        desviaciones=RepositorioDesviacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
    )


def obtener_eliminar_trazo(sesion: SesionRLS, ctx: ContextoActual) -> EliminarTrazo:
    return EliminarTrazo(
        trazos=RepositorioTrazosSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        desviaciones=RepositorioDesviacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
        tomas=_sincronizador_de_tomas(sesion),
        red=_red_de_muros(sesion, ctx),
        muebles=_recorridos_de_muebles(sesion),
        origenes=RepositorioOrigenesDeInstalacionSQL(sesion),
        autotrazo=_autotrazo_de_instalaciones(sesion),
    )


def obtener_transformar_trazos(sesion: SesionRLS, ctx: ContextoActual) -> TransformarTrazos:
    return TransformarTrazos(
        trazos=RepositorioTrazosSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        tomas=_sincronizador_de_tomas(sesion),
        red=_red_de_muros(sesion, ctx),
        autotrazo=_autotrazo_de_instalaciones(sesion),
    )


def obtener_quitar_hueco(sesion: SesionRLS, ctx: ContextoActual) -> QuitarHueco:
    return QuitarHueco(
        trazos=RepositorioTrazosSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        desviaciones=RepositorioDesviacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
        tomas=_sincronizador_de_tomas(sesion),
    )


def obtener_calibrar_escala(sesion: SesionRLS, ctx: ContextoActual) -> CalibrarEscalaDePlano:
    return CalibrarEscalaDePlano(
        planos=RepositorioPlanosSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        desviaciones=RepositorioDesviacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
        tomas=_sincronizador_de_tomas(sesion),
        al_cambiar_la_escala=_medir_de_nuevo(sesion, ctx),
    )


def _medir_de_nuevo(sesion: SesionRLS, ctx: ContextoActual) -> Callable[[UUID, Decimal], Awaitable[None]]:
    """Lo guardado en metros que sigue a la escala de una hoja: dónde van sus vanos y castillos a mano, los m² de sus espacios y subzonas, y sus castillos por regla."""
    recintos = SincronizarRecintos(recintos=RepositorioRecintosSQL(sesion))
    red = _red_de_muros(sesion, ctx)

    async def medir(plano_id: UUID, factor: Decimal) -> None:
        # Primero lo colocado: las jambas y la separación se colocan alrededor de los vanos y de los castillos a mano.
        if factor != 1:
            await red.reescalar_lo_colocado(plano_id, factor)
        await recintos.al_calibrar(plano_id)
        await red.reponer_castillos_de_la_hoja(plano_id)

    return medir


def obtener_gestionar_elementos_parametricos(sesion: SesionRLS) -> GestionarElementosParametricos:
    elementos = RepositorioElementosParametricosSQL(sesion)
    return GestionarElementosParametricos(
        elementos=elementos,
        insumos=RepositorioInsumosDeElementoSQL(sesion),
        versiones=RepositorioVersionesDeElementoSQL(sesion),
        versiones_de_concepto=RepositorioVersionesConceptoSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        sincronizador=_sincronizador_de_tomas(sesion, elementos),
    )


def _mamposteria_del_muro(sesion: SesionRLS) -> MamposteriaDelMuro:
    return MamposteriaDelMuro(
        elementos=RepositorioElementosParametricosSQL(sesion),
        trazos=RepositorioTrazosSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        desviaciones=RepositorioDesviacionesSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
        tramos_de_zona=GestionarZonasDeLosa(
            zonas=RepositorioZonasDeLosaSQL(sesion), trazos=RepositorioTrazosSQL(sesion), uow=UnidadDeTrabajoSQL(sesion)
        ).tramos_del_muro_nuevo,
    )


def obtener_gestionar_plantillas_de_muro(sesion: SesionRLS) -> GestionarPlantillasDeMuro:
    return GestionarPlantillasDeMuro(
        plantillas=RepositorioPlantillasDeMuroSQL(sesion),
        elementos=RepositorioElementosParametricosSQL(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
        trazos=RepositorioTrazosSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        tomas=_sincronizador_de_tomas(sesion),
        mamposteria=_mamposteria_del_muro(sesion),
        catalogos=obtener_catalogos_de_artefacto(sesion),
        red=_red_de_muros(sesion, None),
        capas=RepositorioCapasDeMuroSQL(sesion),
    )


def obtener_gestionar_artefactos(sesion: SesionRLS) -> GestionarArtefactos:
    return GestionarArtefactos(
        artefactos=RepositorioArtefactosGeneralesSQL(sesion), uow=UnidadDeTrabajoSQL(sesion), catalogos=obtener_catalogos_de_artefacto(sesion),
        parametrico=RepositorioParametricoSQL(sesion), precios=RepositorioPlantillasDeMuroSQL(sesion), tomas=_sincronizador_de_tomas(sesion),
    )


def obtener_colocar_artefactos(sesion: SesionRLS) -> ColocarArtefactos:
    return ColocarArtefactos(
        artefactos=RepositorioArtefactosGeneralesSQL(sesion), uow=UnidadDeTrabajoSQL(sesion), tomas=_sincronizador_de_tomas(sesion),
        dejar_de_contar=_dejar_de_contar(sesion), muebles=_recorridos_de_muebles(sesion),
        autotrazo=_autotrazo_de_instalaciones(sesion),
    )


def obtener_cargar_boquillas(sesion: SesionRLS) -> CargarBoquillas:
    return CargarBoquillas(
        artefactos=obtener_gestionar_artefactos(sesion), repo=RepositorioArtefactosGeneralesSQL(sesion), muebles=RepositorioMueblesSQL(sesion),
        catalogos=RepositorioCatalogosDeArtefactoSQL(sesion), vanos_version=RepositorioVanosVersionSQL(sesion), uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_gestionar_juegos(sesion: SesionRLS) -> GestionarJuegos:
    return GestionarJuegos(
        repo=RepositorioArtefactosGeneralesSQL(sesion), muebles=RepositorioMueblesSQL(sesion), colocar=obtener_colocar_artefactos(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_cargar_muebles(sesion: SesionRLS) -> CargarMuebles:
    return CargarMuebles(
        artefactos=obtener_gestionar_artefactos(sesion), repo=RepositorioArtefactosGeneralesSQL(sesion), muebles=RepositorioMueblesSQL(sesion),
        juegos=obtener_gestionar_juegos(sesion), catalogos=RepositorioCatalogosDeArtefactoSQL(sesion), uow=UnidadDeTrabajoSQL(sesion),
    )


GestionarJuegosDep = Annotated[GestionarJuegos, Depends(obtener_gestionar_juegos)]
CargarMueblesDep = Annotated[CargarMuebles, Depends(obtener_cargar_muebles)]
CargarBoquillasDep = Annotated[CargarBoquillas, Depends(obtener_cargar_boquillas)]
GestionarArtefactosDep = Annotated[GestionarArtefactos, Depends(obtener_gestionar_artefactos)]
ColocarArtefactosDep = Annotated[ColocarArtefactos, Depends(obtener_colocar_artefactos)]


def obtener_gestionar_capas_de_acabado(sesion: SesionRLS) -> GestionarCapasDeAcabado:
    return GestionarCapasDeAcabado(repo=RepositorioCapasDeMuroSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


def obtener_capas_del_muro(sesion: SesionRLS) -> CapasDelMuro:
    return CapasDelMuro(
        repo=RepositorioCapasDeMuroSQL(sesion),
        medidor=_medidor_de_capas(sesion),
        plantillas=RepositorioPlantillasDeMuroSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        tomas=_sincronizador_de_tomas(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_partidas_de_capa(sesion: SesionRLS) -> PartidasDeCapa:
    return PartidasDeCapa(
        repo=RepositorioCapasDeMuroSQL(sesion),
        medidor=_medidor_de_capas(sesion),
        parametrico=RepositorioParametricoSQL(sesion),
        tomas=_sincronizador_de_tomas(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_catalogos_de_artefacto(sesion: SesionRLS) -> CatalogosDeArtefacto:
    return CatalogosDeArtefacto(repo=RepositorioCatalogosDeArtefactoSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


def _zonas_de_losa(sesion: SesionRLS, tomas: SincronizarTomas | None = None) -> GestionarZonasDeLosa:
    return GestionarZonasDeLosa(
        zonas=RepositorioZonasDeLosaSQL(sesion),
        trazos=RepositorioTrazosSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        tomas=tomas,
    )


def obtener_gestionar_zonas_de_losa(sesion: SesionRLS) -> GestionarZonasDeLosa:
    """Sin sincronizador: es la que usan quienes solo leen, entre ellos el propio sincronizador."""
    return _zonas_de_losa(sesion)


def obtener_zonas_de_losa_que_rehacen(sesion: SesionRLS) -> GestionarZonasDeLosa:
    """La de las rutas, que cambian losas y rehacen la obra."""
    return _zonas_de_losa(sesion, _sincronizador_de_tomas(sesion))


def obtener_consultar_fachada_por_bandas(sesion: SesionRLS) -> ConsultarFachadaPorBandas:
    return ConsultarFachadaPorBandas(
        zonas=obtener_gestionar_zonas_de_losa(sesion),
        repo_zonas=RepositorioZonasDeLosaSQL(sesion),
        trazos=RepositorioTrazosSQL(sesion),
    )


def _red_de_muros(sesion: SesionRLS, ctx: ContextoActual | None, *, con_alturas: bool = False) -> GestionarRedDeMuros:
    """La red de muros por nodos (fase 2.1). Sin `con_alturas` es la liviana (altas, bajas y consultas: la usan los casos de uso de trazos); con ella puede reevaluar la altura
    de un tramo contra las losas al moverlo (acción de la red), que arma más piezas y por eso no se arma en cada alta de trazo."""
    reevaluar = None
    if con_alturas:
        aplicar = AplicarZonaAlMuro(
            zonas=obtener_gestionar_zonas_de_losa(sesion),
            enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
            conversiones=obtener_conversion_del_enlace(sesion, ctx),
            vanos=obtener_gestionar_vanos(sesion, ctx),
        )

        async def reevaluar(trazo_id: UUID, rol: Rol, usuario_id: UUID, detectada_en: datetime) -> bool:
            return await aplicar.reevaluar(trazo_id, rol=rol, usuario_id=usuario_id, detectada_en=detectada_en)

    return GestionarRedDeMuros(
        red=RepositorioRedDeMurosSQL(sesion),
        trazos=RepositorioTrazosSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        desviaciones=RepositorioDesviacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
        tomas=_sincronizador_de_tomas(sesion),
        reevaluar_altura=reevaluar,
        castillos=RepositorioCastillosDeRedSQL(sesion),
        recintos=SincronizarRecintos(recintos=RepositorioRecintosSQL(sesion)),
    )


def obtener_gestionar_castillos_de_la_red(sesion: SesionRLS, ctx: ContextoActual) -> GestionarCastillosDeLaRed:
    return GestionarCastillosDeLaRed(
        red=_red_de_muros(sesion, ctx, con_alturas=True),
        castillos=RepositorioCastillosDeRedSQL(sesion),
        red_repo=RepositorioRedDeMurosSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        trazos=RepositorioTrazosSQL(sesion),
    )


def obtener_gestionar_cimentacion_de_red(sesion: SesionRLS, ctx: ContextoActual) -> GestionarCimentacionDeRed:
    return GestionarCimentacionDeRed(
        red=_red_de_muros(sesion, ctx), red_repo=RepositorioRedDeMurosSQL(sesion), cimentacion=RepositorioCimentacionDeRedSQL(sesion), zonas=RepositorioZonasDeLosaSQL(sesion),
        tomas=_sincronizador_de_tomas(sesion), uow=UnidadDeTrabajoSQL(sesion), apoyos=RepositorioApoyoDeHojasSQL(sesion),
    )


def obtener_gestionar_canceles_de_bano(sesion: SesionRLS, ctx: ContextoActual) -> GestionarCancelesDeBano:
    return GestionarCancelesDeBano(repo=RepositorioCarpinteriaSQL(sesion), tomas=_sincronizador_de_tomas(sesion), uow=UnidadDeTrabajoSQL(sesion))


def obtener_gestionar_domos(sesion: SesionRLS, ctx: ContextoActual) -> GestionarDomos:
    return GestionarDomos(repo=RepositorioCarpinteriaSQL(sesion), tomas=_sincronizador_de_tomas(sesion), uow=UnidadDeTrabajoSQL(sesion))


def obtener_gestionar_red_de_muros(sesion: SesionRLS, ctx: ContextoActual) -> GestionarRedDeMuros:
    return _red_de_muros(sesion, ctx, con_alturas=True)


def obtener_aplicar_zona_al_muro(sesion: SesionRLS, ctx: ContextoActual) -> AplicarZonaAlMuro:
    return AplicarZonaAlMuro(
        zonas=obtener_gestionar_zonas_de_losa(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        conversiones=obtener_conversion_del_enlace(sesion, ctx),
        vanos=obtener_gestionar_vanos(sesion, ctx),
    )


def obtener_gestionar_insumos_de_elemento(sesion: SesionRLS) -> GestionarInsumosDeElemento:
    return GestionarInsumosDeElemento(
        elementos=RepositorioElementosParametricosSQL(sesion),
        insumos=RepositorioInsumosDeElementoSQL(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_flujo_de_conceptos_nuevos(sesion: SesionRLS, *, con_alta: bool = False) -> FlujoDeConceptosNuevos:
    """El flujo único de conceptos nuevos. Las familias de elementos solo PROPONEN con él (y no pueden armar el sincronizador de tomas: ese construye a las
    mismas familias); la bandeja de Control de obra lo pide `con_alta`: da de alta el concepto en el catálogo y rehace las tomas de las obras."""
    elementos = RepositorioElementosParametricosSQL(sesion)
    return FlujoDeConceptosNuevos(
        propuestas=RepositorioPropuestasDeEstructuraSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
        unidades=RepositorioInsumosDeElementoSQL(sesion),
        elementos=elementos,
        sincronizador=_sincronizador_de_tomas(sesion, elementos) if con_alta else None,
    )


def obtener_flujo_de_conceptos_nuevos_con_alta(sesion: SesionRLS) -> FlujoDeConceptosNuevos:
    return obtener_flujo_de_conceptos_nuevos(sesion, con_alta=True)


def obtener_gestionar_propuestas_de_estructura(sesion: SesionRLS) -> GestionarPropuestasDeEstructura:
    return GestionarPropuestasDeEstructura(
        flujo=obtener_flujo_de_conceptos_nuevos(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
        insumos=RepositorioInsumosDeElementoSQL(sesion),
    )


def obtener_gestionar_propuestas_de_baston(sesion: SesionRLS) -> GestionarPropuestasDeBaston:
    return GestionarPropuestasDeBaston(
        flujo=obtener_flujo_de_conceptos_nuevos(sesion),
    )


def obtener_gestionar_propuestas_de_sillar(sesion: SesionRLS) -> GestionarPropuestasDeSillar:
    return GestionarPropuestasDeSillar(
        flujo=obtener_flujo_de_conceptos_nuevos(sesion),
    )


def obtener_gestionar_propuestas_de_losa(sesion: SesionRLS) -> GestionarPropuestasDeLosa:
    return GestionarPropuestasDeLosa(
        flujo=obtener_flujo_de_conceptos_nuevos(sesion),
    )


def _matriz_de_losa(sesion: SesionRLS, sincronizador: SincronizarTomas | None = None) -> GestionarMatrizDeLosa:
    return GestionarMatrizDeLosa(
        zonas=RepositorioZonasDeLosaSQL(sesion),
        elementos=RepositorioElementosDeLosaSQL(sesion),
        drivers=_drivers(sesion),  # solo lee: el sincronizador construye esto
        propuestas=obtener_gestionar_propuestas_de_losa(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
        insumos=RepositorioInsumosDeElementoSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        parametrico=RepositorioParametricoSQL(sesion),
        sincronizador=sincronizador,
    )


def obtener_gestionar_propuestas_de_relleno(sesion: SesionRLS) -> GestionarPropuestasDeRelleno:
    return GestionarPropuestasDeRelleno(
        flujo=obtener_flujo_de_conceptos_nuevos(sesion),
    )


def _relleno_de_zona(sesion: SesionRLS, sincronizador: SincronizarTomas | None = None) -> GestionarRellenos:
    return GestionarRellenos(
        zonas=RepositorioZonasDeLosaSQL(sesion),
        rellenos=RepositorioRellenosDeZonaSQL(sesion),
        propuestas=obtener_gestionar_propuestas_de_relleno(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
        insumos=RepositorioInsumosDeElementoSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        parametrico=RepositorioParametricoSQL(sesion),
        sincronizador=sincronizador,
    )


def obtener_gestionar_rellenos(sesion: SesionRLS) -> GestionarRellenos:
    # La que escribe rellenos rehace las tomas de la obra (el espacio puede venir del polígono) (0144).
    return _relleno_de_zona(sesion, _sincronizador_de_tomas(sesion))


def obtener_gestionar_propuestas_de_escalera(sesion: SesionRLS) -> GestionarPropuestasDeEscalera:
    return GestionarPropuestasDeEscalera(
        flujo=obtener_flujo_de_conceptos_nuevos(sesion),
    )


def _escalera_de_zona(sesion: SesionRLS, sincronizador: SincronizarTomas | None = None) -> GestionarEscaleras:
    return GestionarEscaleras(
        zonas=RepositorioZonasDeLosaSQL(sesion),
        escaleras=RepositorioEscalerasDeZonaSQL(sesion),
        propuestas=obtener_gestionar_propuestas_de_escalera(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
        insumos=RepositorioInsumosDeElementoSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        parametrico=RepositorioParametricoSQL(sesion),
        sincronizador=sincronizador,
    )


def _cimiento_de_zona(sesion: SesionRLS, sincronizador: SincronizarTomas | None = None) -> GestionarCimientos:
    return GestionarCimientos(
        zonas=RepositorioZonasDeLosaSQL(sesion),
        cimientos=RepositorioCimientosDeZonaSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        parametrico=RepositorioParametricoSQL(sesion),
        sincronizador=sincronizador,
        zapatas=RepositorioZapatasCorridasDeZonaSQL(sesion),
    )


def obtener_gestionar_cimientos(sesion: SesionRLS) -> GestionarCimientos:
    # La que escribe cimientos rehace las tomas de la obra (el cimiento se mide en la partida de su espacio) (0146).
    return _cimiento_de_zona(sesion, _sincronizador_de_tomas(sesion))


def obtener_gestionar_propuestas_de_muro_de_concreto(sesion: SesionRLS) -> GestionarPropuestasDeMuroDeConcreto:
    return GestionarPropuestasDeMuroDeConcreto(
        flujo=obtener_flujo_de_conceptos_nuevos(sesion),
    )


def _muro_de_concreto_de_zona(sesion: SesionRLS, sincronizador: SincronizarTomas | None = None) -> GestionarMurosDeConcreto:
    return GestionarMurosDeConcreto(
        zonas=RepositorioZonasDeLosaSQL(sesion),
        muros=RepositorioMurosDeConcretoDeZonaSQL(sesion),
        resolutor=obtener_gestionar_zonas_de_losa(sesion),
        trazos=RepositorioTrazosSQL(sesion),
        propuestas=obtener_gestionar_propuestas_de_muro_de_concreto(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        parametrico=RepositorioParametricoSQL(sesion),
        sincronizador=sincronizador,
    )


def obtener_gestionar_muros_de_concreto(sesion: SesionRLS) -> GestionarMurosDeConcreto:
    # La que escribe muros de concreto rehace las tomas de la obra (el muro se mide en la partida de su espacio) (0151).
    return _muro_de_concreto_de_zona(sesion, _sincronizador_de_tomas(sesion))


def obtener_gestionar_propuestas_de_zapata_corrida(sesion: SesionRLS) -> GestionarPropuestasDeZapataCorrida:
    return GestionarPropuestasDeZapataCorrida(
        flujo=obtener_flujo_de_conceptos_nuevos(sesion),
    )


def _zapata_corrida_de_zona(sesion: SesionRLS, sincronizador: SincronizarTomas | None = None) -> GestionarZapatasCorridas:
    return GestionarZapatasCorridas(
        zonas=RepositorioZonasDeLosaSQL(sesion),
        zapatas=RepositorioZapatasCorridasDeZonaSQL(sesion),
        cimientos=RepositorioCimientosDeZonaSQL(sesion),
        propuestas=obtener_gestionar_propuestas_de_zapata_corrida(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        parametrico=RepositorioParametricoSQL(sesion),
        sincronizador=sincronizador,
    )


def obtener_gestionar_propuestas_de_instalacion(sesion: SesionRLS) -> GestionarPropuestasDeInstalacion:
    return GestionarPropuestasDeInstalacion(
        flujo=obtener_flujo_de_conceptos_nuevos(sesion),
    )


def _dejar_de_contar(sesion: SesionRLS) -> DejarDeContar:
    return DejarDeContar(
        salidas=RepositorioSalidasQueCuentanSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        desviaciones=RepositorioDesviacionesSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
    )


def obtener_salidas_en_otra_partida(sesion: SesionRLS) -> SalidasEnOtraPartida:
    return SalidasEnOtraPartida(
        salidas=RepositorioSalidasQueCuentanSQL(sesion),
        dejar=_dejar_de_contar(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        sincronizador=_sincronizador_de_tomas(sesion),
    )


def _instalacion_hidrosanitaria_de_zona(sesion: SesionRLS, sincronizador: SincronizarTomas | None = None) -> GestionarInstalacionesHidrosanitarias:
    gestor = GestionarInstalacionesHidrosanitarias(
        zonas=RepositorioZonasDeLosaSQL(sesion),
        instalaciones=RepositorioInstalacionesHidrosanitariasDeZonaSQL(sesion),
        propuestas=obtener_gestionar_propuestas_de_instalacion(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        parametrico=RepositorioParametricoSQL(sesion),
        sincronizador=sincronizador,
        origenes=RepositorioOrigenesDeInstalacionSQL(sesion),
        dejar_de_contar=_dejar_de_contar(sesion),
    )
    gestor.de_muebles = _lector_de_muebles(sesion)
    return gestor


def obtener_gestionar_propuestas_de_instalacion_electrica(sesion: SesionRLS) -> GestionarPropuestasDeInstalacionElectrica:
    return GestionarPropuestasDeInstalacionElectrica(
        flujo=obtener_flujo_de_conceptos_nuevos(sesion),
    )


def _instalacion_electrica_de_zona(sesion: SesionRLS, sincronizador: SincronizarTomas | None = None) -> GestionarInstalacionesElectricas:
    gestor = GestionarInstalacionesElectricas(
        zonas=RepositorioZonasDeLosaSQL(sesion),
        instalaciones=RepositorioInstalacionesElectricasDeZonaSQL(sesion),
        propuestas=obtener_gestionar_propuestas_de_instalacion_electrica(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        parametrico=RepositorioParametricoSQL(sesion),
        sincronizador=sincronizador,
        origenes=RepositorioOrigenesDeInstalacionSQL(sesion),
        dejar_de_contar=_dejar_de_contar(sesion),
    )
    gestor.de_muebles = _lector_de_muebles(sesion)
    gestor.armador = _circuitos_de_la_hoja(sesion)
    return gestor


def _circuitos_de_la_hoja(sesion: SesionRLS) -> CircuitosDeLaHoja:
    return CircuitosDeLaHoja(
        circuitos=RepositorioCircuitosElectricosSQL(sesion), instalaciones=RepositorioInstalacionesElectricasDeZonaSQL(sesion),
        origenes=RepositorioOrigenesDeInstalacionSQL(sesion), zonas=RepositorioZonasDeLosaSQL(sesion), muebles=RepositorioMueblesSQL(sesion),
        lector=_lector_de_muebles(sesion),
    )


def obtener_gestionar_circuitos(sesion: SesionRLS) -> GestionarCircuitos:
    return GestionarCircuitos(
        armador=_circuitos_de_la_hoja(sesion), circuitos=RepositorioCircuitosElectricosSQL(sesion), uow=UnidadDeTrabajoSQL(sesion),
        sincronizador=_sincronizador_de_tomas(sesion),
    )


def obtener_gestionar_instalaciones_electricas(sesion: SesionRLS) -> GestionarInstalacionesElectricas:
    # La que escribe salidas y recorridos eléctricos rehace las tomas de la obra (cada una se mide en la partida de su espacio) (0156).
    return _instalacion_electrica_de_zona(sesion, _sincronizador_de_tomas(sesion))


def obtener_gestionar_instalaciones_hidrosanitarias(sesion: SesionRLS) -> GestionarInstalacionesHidrosanitarias:
    # La que escribe salidas y recorridos rehace las tomas de la obra (cada una se mide en la partida de su espacio) (0153).
    return _instalacion_hidrosanitaria_de_zona(sesion, _sincronizador_de_tomas(sesion))


def obtener_gestionar_propuestas_de_instalacion_de_gas(sesion: SesionRLS) -> GestionarPropuestasDeInstalacionDeGas:
    return GestionarPropuestasDeInstalacionDeGas(
        flujo=obtener_flujo_de_conceptos_nuevos(sesion),
    )


def _instalacion_de_gas_de_zona(sesion: SesionRLS, sincronizador: SincronizarTomas | None = None) -> GestionarInstalacionesDeGas:
    gestor = GestionarInstalacionesDeGas(
        zonas=RepositorioZonasDeLosaSQL(sesion),
        instalaciones=RepositorioInstalacionesDeGasDeZonaSQL(sesion),
        propuestas=obtener_gestionar_propuestas_de_instalacion_de_gas(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        parametrico=RepositorioParametricoSQL(sesion),
        sincronizador=sincronizador,
        origenes=RepositorioOrigenesDeInstalacionSQL(sesion),
        dejar_de_contar=_dejar_de_contar(sesion),
    )
    gestor.de_muebles = _lector_de_muebles(sesion)
    return gestor


def _lector_de_muebles(sesion: SesionRLS) -> LectorDeMuebles:
    return LectorDeMuebles(
        artefactos=RepositorioArtefactosGeneralesSQL(sesion), muebles=RepositorioMueblesSQL(sesion), parametrico=RepositorioParametricoSQL(sesion)
    )


def _recorridos_de_muebles(sesion: SesionRLS) -> RecorridosDeMuebles:
    """Traza los recorridos de los muebles con los mismos gestores de las salidas; los orígenes, los muros y las zonas se leen una vez por operación."""
    origenes = OrigenesConMemoria(RepositorioOrigenesDeInstalacionSQL(sesion))
    zonas = ZonasConMemoria(RepositorioZonasDeLosaSQL(sesion))
    gestores: list[Any] = [_instalacion_electrica_de_zona(sesion), _instalacion_hidrosanitaria_de_zona(sesion), _instalacion_de_gas_de_zona(sesion)]
    for g in gestores:
        g._origenes, g._zonas = origenes, zonas
    return RecorridosDeMuebles(lector=_lector_de_muebles(sesion), muebles=RepositorioMueblesSQL(sesion), gestores=gestores, memorias=(origenes, zonas))


def _autotrazo_de_instalaciones(sesion: SesionRLS) -> AutotrazoDeInstalaciones:
    """El autotrazo de los recorridos (0175): reparte entre los gestores de cada instalación y oye cuando se mueve un trazo. Las tomas de la obra las rehace él mismo."""
    return AutotrazoDeInstalaciones(
        gestores=[_instalacion_electrica_de_zona(sesion), _instalacion_hidrosanitaria_de_zona(sesion), _instalacion_de_gas_de_zona(sesion)],
        origenes=RepositorioOrigenesDeInstalacionSQL(sesion),
        sincronizador=_sincronizador_de_tomas(sesion),
        muebles=_recorridos_de_muebles(sesion),
    )


def obtener_autotrazo_de_instalaciones(sesion: SesionRLS) -> AutotrazoDeInstalaciones:
    return _autotrazo_de_instalaciones(sesion)


def obtener_gestionar_alineacion_de_hojas(sesion: SesionRLS) -> GestionarAlineacionDeHojas:
    return GestionarAlineacionDeHojas(alineaciones=RepositorioAlineacionDeHojasSQL(sesion), uow=UnidadDeTrabajoSQL(sesion), autotrazo=_autotrazo_de_instalaciones(sesion))


def obtener_gestionar_apoyo_de_hojas(sesion: SesionRLS) -> GestionarApoyoDeHojas:
    return GestionarApoyoDeHojas(
        alineaciones=RepositorioApoyoDeHojasSQL(sesion), mismo_nivel=RepositorioAlineacionDeHojasSQL(sesion), uow=UnidadDeTrabajoSQL(sesion),
        autotrazo=_autotrazo_de_instalaciones(sesion),
    )


def obtener_gestionar_origenes_de_instalacion(sesion: SesionRLS) -> GestionarOrigenesDeInstalacion:
    return GestionarOrigenesDeInstalacion(origenes=RepositorioOrigenesDeInstalacionSQL(sesion), uow=UnidadDeTrabajoSQL(sesion), autotrazo=_autotrazo_de_instalaciones(sesion))


def obtener_gestionar_instalaciones_de_gas(sesion: SesionRLS) -> GestionarInstalacionesDeGas:
    # La que escribe salidas y recorridos de gas rehace las tomas de la obra (cada una se mide en la partida de su espacio) (0155).
    return _instalacion_de_gas_de_zona(sesion, _sincronizador_de_tomas(sesion))


def obtener_gestionar_zapatas_corridas(sesion: SesionRLS) -> GestionarZapatasCorridas:
    # La que escribe zapatas rehace las tomas de la obra (la zapata se mide en la partida de su espacio) (0152).
    return _zapata_corrida_de_zona(sesion, _sincronizador_de_tomas(sesion))


def obtener_gestionar_escaleras(sesion: SesionRLS) -> GestionarEscaleras:
    # La que escribe escaleras rehace las tomas de la obra (la escalera se mide en la partida de su espacio) (0145).
    return _escalera_de_zona(sesion, _sincronizador_de_tomas(sesion))


def obtener_gestionar_matriz_de_losa(sesion: SesionRLS) -> GestionarMatrizDeLosa:
    # La que escribe elementos rehace las tomas de la obra cuando lo asignado a un espacio cambia (0143).
    return _matriz_de_losa(sesion, _sincronizador_de_tomas(sesion))


def obtener_gestionar_niveles_de_piso_a_techo(sesion: SesionRLS, ctx: ContextoActual) -> GestionarNivelesDePisoATecho:
    return GestionarNivelesDePisoATecho(
        niveles=RepositorioNivelesDePisoATechoSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        aplicar=obtener_aplicar_zona_al_muro(sesion, ctx),
        tomas=_sincronizador_de_tomas(sesion),
        niveles_de_obra=obtener_gestionar_niveles_de_obra(sesion),
    )


def obtener_gestionar_niveles_de_obra(sesion: SesionRLS) -> GestionarNivelesDeObra:
    return GestionarNivelesDeObra(
        niveles=RepositorioNivelesDeObraSQL(sesion), uow=UnidadDeTrabajoSQL(sesion), tomas=_sincronizador_de_tomas(sesion),
        usos=RecalculadorDeUsosDeLosa(RepositorioNivelesDePisoATechoSQL(sesion)),
    )


def obtener_gestionar_espacios(sesion: SesionRLS) -> GestionarEspacios:
    return GestionarEspacios(
        espacios=RepositorioEspaciosSQL(sesion), uow=UnidadDeTrabajoSQL(sesion), tomas=_sincronizador_de_tomas(sesion)
    )


def obtener_gestionar_tipos_de_espacio(sesion: SesionRLS) -> GestionarTiposDeEspacio:
    return GestionarTiposDeEspacio(
        tipos=RepositorioTiposDeEspacioSQL(sesion), uow=UnidadDeTrabajoSQL(sesion), acabados=RepositorioAcabadosDeEspacioSQL(sesion), tomas=_sincronizador_de_tomas(sesion)
    )


def obtener_gestionar_acabados_de_espacio(sesion: SesionRLS) -> GestionarAcabadosDeEspacio:
    return GestionarAcabadosDeEspacio(repo=RepositorioAcabadosDeEspacioSQL(sesion), medidor=_medidor_de_acabados(sesion))


def obtener_armar_laminas(sesion: SesionRLS, ctx: ContextoActual) -> ArmarLaminas:
    """Las láminas constructivas: los mismos repos y casos de uso con que el Cuantificador mide, más los ejes y el norte de la hoja."""
    elementos = RepositorioElementosParametricosSQL(sesion)
    return ArmarLaminas(
        planos=RepositorioPlanosSQL(sesion), laminas=RepositorioLaminasSQL(sesion), trazos=RepositorioTrazosSQL(sesion),
        tomas=_sincronizador_de_tomas(sesion, elementos), elementos=elementos, castillos=obtener_gestionar_castillos_de_la_red(sesion, ctx),
        recintos=obtener_gestionar_recintos(sesion), capas=_medidor_de_capas(sesion), uow=UnidadDeTrabajoSQL(sesion),
        acabados=_medidor_de_acabados(sesion), espacios=RepositorioAcabadosDeEspacioSQL(sesion), zonas=RepositorioZonasDeLosaSQL(sesion),
        electricas=_instalacion_electrica_de_zona(sesion), hidrosanitarias=_instalacion_hidrosanitaria_de_zona(sesion),
        gas=RepositorioInstalacionesDeGasDeZonaSQL(sesion), muebles=_lector_de_muebles(sesion), repo_muebles=RepositorioMueblesSQL(sesion),
        artefactos=RepositorioArtefactosGeneralesSQL(sesion), origenes=RepositorioOrigenesDeInstalacionSQL(sesion),
        parametrico=RepositorioParametricoSQL(sesion),
    )


def obtener_gestionar_recintos(sesion: SesionRLS) -> GestionarRecintos:
    repo = RepositorioRecintosSQL(sesion)
    return GestionarRecintos(
        recintos=repo, sincronizar=SincronizarRecintos(recintos=repo), uow=UnidadDeTrabajoSQL(sesion), tomas=_sincronizador_de_tomas(sesion)
    )


def obtener_gestionar_subzonas_de_espacio(sesion: SesionRLS) -> GestionarSubzonasDeEspacio:
    return GestionarSubzonasDeEspacio(
        recintos=RepositorioRecintosSQL(sesion), uow=UnidadDeTrabajoSQL(sesion), acabados=RepositorioAcabadosDeEspacioSQL(sesion), tomas=_sincronizador_de_tomas(sesion)
    )


def obtener_gestionar_espacios_de_prototipo(sesion: SesionRLS) -> GestionarEspaciosDePrototipo:
    return GestionarEspaciosDePrototipo(plantillas=RepositorioEspaciosPrototipoSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


def obtener_gestionar_versiones_de_prototipo(sesion: SesionRLS) -> GestionarVersionesDePrototipo:
    return GestionarVersionesDePrototipo(versiones=RepositorioVersionesDePrototipoSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


def obtener_crear_diseno_de_prototipo(sesion: SesionRLS) -> CrearDisenoDePrototipo:
    return CrearDisenoDePrototipo(
        obras=RepositorioObrasSQL(sesion),
        clusters=RepositorioClustersSQL(sesion),
        diseno=RepositorioDisenoDePrototipoSQL(sesion),
        arbol=obtener_arbol_de_obra(sesion),
        preparar=obtener_preparar_obra_nueva(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_consultar_diseno_de_prototipo(sesion: SesionRLS) -> ConsultarDisenoDePrototipo:
    return ConsultarDisenoDePrototipo(
        diseno=RepositorioDisenoDePrototipoSQL(sesion), partes=RepositorioPartesSQL(sesion), tomas=_sincronizador_de_tomas(sesion)
    )


def obtener_publicar_diseno_de_prototipo(sesion: SesionRLS) -> PublicarDisenoDePrototipo:
    return PublicarDisenoDePrototipo(diseno=RepositorioDisenoDePrototipoSQL(sesion), partes=RepositorioPartesSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


def obtener_version_de_la_obra(sesion: SesionRLS) -> VersionDeLaObra:
    return VersionDeLaObra(versiones=RepositorioVersionesDePrototipoSQL(sesion), uow=UnidadDeTrabajoSQL(sesion), tomas=_sincronizador_de_tomas(sesion))


def obtener_herencia_de_espacios(sesion: SesionRLS) -> HerenciaDeEspacios:
    return HerenciaDeEspacios(
        plantillas=RepositorioEspaciosPrototipoSQL(sesion),
        espacios=RepositorioEspaciosSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        tomas=_sincronizador_de_tomas(sesion),
    )


def obtener_gestionar_propuestas_de_tabique(sesion: SesionRLS) -> GestionarPropuestasDeTabique:
    return GestionarPropuestasDeTabique(
        flujo=obtener_flujo_de_conceptos_nuevos(sesion),
    )


def obtener_gestionar_conceptos_de_elemento(sesion: SesionRLS) -> GestionarConceptosDeElemento:
    elementos = RepositorioElementosParametricosSQL(sesion)
    return GestionarConceptosDeElemento(
        elementos=elementos,
        versiones=RepositorioVersionesDeElementoSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        sincronizador=_sincronizador_de_tomas(sesion, elementos),
        flujo=obtener_flujo_de_conceptos_nuevos(sesion),
    )


def obtener_cargar_semilla_de_confinado(sesion: SesionRLS) -> CargarSemillaDeConfinado:
    elementos = RepositorioElementosParametricosSQL(sesion)
    return CargarSemillaDeConfinado(
        elementos=elementos,
        elementos_uc=obtener_gestionar_elementos_parametricos(sesion),
        conceptos_uc=obtener_gestionar_conceptos_de_elemento(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_actualizar_apu_desde_elemento(sesion: SesionRLS) -> ActualizarApuDesdeElemento:
    return ActualizarApuDesdeElemento(
        elementos=RepositorioElementosParametricosSQL(sesion),
        insumos=RepositorioInsumosDeElementoSQL(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
        versiones=RepositorioVersionesDeElementoSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_autorizar_elementos(sesion: SesionRLS) -> AutorizarElementos:
    elementos = RepositorioElementosParametricosSQL(sesion)
    sincronizador = _sincronizador_de_tomas(sesion, elementos)
    versiones = RepositorioVersionesDeElementoSQL(sesion)
    insumos = RepositorioInsumosDeElementoSQL(sesion)
    return AutorizarElementos(
        elementos=elementos,
        versiones=versiones,
        conceptos=RepositorioConceptosSQL(sesion),
        insumos=insumos,
        uow=UnidadDeTrabajoSQL(sesion),
        elementos_uc=GestionarElementosParametricos(
            elementos=elementos, insumos=insumos, versiones=versiones, uow=UnidadDeTrabajoSQL(sesion), sincronizador=sincronizador,
            versiones_de_concepto=RepositorioVersionesConceptoSQL(sesion),
        ),
        apu_uc=obtener_actualizar_apu_desde_elemento(sesion),
        sincronizador=sincronizador,
    )


def obtener_gestionar_correcciones_de_catalogo(sesion: SesionRLS) -> GestionarCorreccionesDeCatalogo:
    return GestionarCorreccionesDeCatalogo(
        correcciones=RepositorioCorreccionesDeCatalogoSQL(sesion), uow=UnidadDeTrabajoSQL(sesion)
    )


def obtener_leer_capas_de_la_obra(sesion: SesionRLS) -> LeerCapasDeLaObra:
    return LeerCapasDeLaObra(parametrico=RepositorioParametricoSQL(sesion))


def obtener_gestionar_numero_de_nivel(sesion: SesionRLS) -> GestionarNumeroDeNivel:
    return GestionarNumeroDeNivel(parametrico=RepositorioParametricoSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


def _drivers(
    sesion: SesionRLS, tomas: SincronizarTomas | None = None, reponer_castillos: Callable[[UUID], Awaitable[None]] | None = None
) -> GestionarDrivers:
    return GestionarDrivers(parametrico=RepositorioParametricoSQL(sesion), uow=UnidadDeTrabajoSQL(sesion), tomas=tomas, reponer_castillos=reponer_castillos)


def obtener_gestionar_drivers(sesion: SesionRLS) -> GestionarDrivers:
    red = _red_de_muros(sesion, None)

    async def reponer(obra_id: UUID) -> None:
        await red.reponer_castillos_de_la_obra(obra_id, datetime.now(UTC))

    return _drivers(sesion, _sincronizador_de_tomas(sesion), reponer)


class DriversDeObraPerezosos:
    """Los drivers vigentes de una obra, pedidos **solo si el cálculo trae `obra_id`**.

    Los cálculos de elementos (`/biblioteca-de-elementos/…/calcular`) son cuentas puras que no piden sesión: sin obra siguen siendo
    exactamente lo que eran (ni token ni base de datos). Con obra, se abre la sesión con RLS del usuario y se leen los drivers
    (una obra fuera de su alcance es 404). Respeta `dependency_overrides` de la aplicación, como cualquier otra dependencia."""

    def __init__(self, request: Request) -> None:
        self._request = request

    def _dependencia(self, funcion: Any) -> Any:
        return self._request.app.dependency_overrides.get(funcion, funcion)

    async def valores(self, obra_id: UUID | None) -> dict[str, Any] | None:
        if obra_id is None:
            return None
        async with AsyncExitStack() as pila:
            contexto = self._dependencia(contexto_actual)
            if contexto is contexto_actual:
                from obractrl.infrastructure.config import obtener_config

                ctx = await contexto_actual(await _bearer(self._request), obtener_config())
            else:
                ctx = contexto()
                if inspect.isawaitable(ctx):
                    ctx = await ctx
            abrir = self._dependencia(sesion_rls)
            if abrir is sesion_rls:
                sesion = await pila.enter_async_context(sesion_con_rls(ctx))
            else:
                sesion = await pila.enter_async_context(asynccontextmanager(abrir)(ctx))
            return await _drivers(sesion).valores(obra_id)


async def obtener_drivers_de_obra(request: Request) -> DriversDeObraPerezosos:
    return DriversDeObraPerezosos(request)


def obtener_gestionar_elementos(sesion: SesionRLS, ctx: ContextoActual) -> GestionarElementos:
    return GestionarElementos(
        elementos=RepositorioElementosSQL(sesion),
        mediciones=RepositorioMedicionesSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        desviaciones=RepositorioDesviacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
    )


def obtener_gestionar_mediciones(sesion: SesionRLS, ctx: ContextoActual) -> GestionarMediciones:
    return GestionarMediciones(
        elementos=RepositorioElementosSQL(sesion),
        mediciones=RepositorioMedicionesSQL(sesion),
        planos=RepositorioPlanosSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        desviaciones=RepositorioDesviacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
    )


def obtener_fijar_vista(sesion: SesionRLS) -> FijarVistaDePlano:
    return FijarVistaDePlano(planos=RepositorioPlanosSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


def obtener_reemplazar_enlace(sesion: SesionRLS, ctx: ContextoActual) -> ReemplazarEnlace:
    return ReemplazarEnlace(
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        desviaciones=RepositorioDesviacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
        tomas=_sincronizador_de_tomas(sesion),
    )


def obtener_conversion_del_enlace(sesion: SesionRLS, ctx: ContextoActual) -> ConversionDelEnlace:
    return ConversionDelEnlace(
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion), reemplazar=obtener_reemplazar_enlace(sesion, ctx)
    )


def obtener_traer_trazo(sesion: SesionRLS, ctx: ContextoActual) -> TraerTrazoAOtraVersion:
    return TraerTrazoAOtraVersion(
        trazos=RepositorioTrazosSQL(sesion),
        planos=RepositorioPlanosSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        desviaciones=RepositorioDesviacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
    )


def obtener_gestionar_enlaces_de_hoja(sesion: SesionRLS) -> GestionarEnlacesDeHoja:
    return GestionarEnlacesDeHoja(
        planos=RepositorioPlanosSQL(sesion),
        enlaces=RepositorioEnlacesDeHojaSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_proponer_trazos(sesion: SesionRLS) -> ProponerTrazos:
    return ProponerTrazos(
        trazos=RepositorioTrazosSQL(sesion),
        planos=RepositorioPlanosSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_aceptar_propuestas(sesion: SesionRLS, ctx: ContextoActual) -> AceptarPropuestas:
    return AceptarPropuestas(
        trazos=RepositorioTrazosSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        desviaciones=RepositorioDesviacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
    )


def obtener_rechazar_propuestas(sesion: SesionRLS) -> RechazarPropuestas:
    return RechazarPropuestas(trazos=RepositorioTrazosSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


def obtener_catalogo_guia(sesion: SesionRLS) -> CatalogoGuia:
    return CatalogoGuia(
        repo=RepositorioCatalogoGuiaSQL(sesion),
        flujo=obtener_flujo_de_conceptos_nuevos(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        sincronizador=_sincronizador_de_tomas(sesion),
    )


def obtener_arbol_de_obra(sesion: SesionRLS) -> ArbolDeObra:
    return ArbolDeObra(
        arbol=RepositorioArbolDeObraSQL(sesion), partes=RepositorioPartesSQL(sesion), uow=UnidadDeTrabajoSQL(sesion), tomas=_sincronizador_de_tomas(sesion)
    )


def obtener_preparar_obra_nueva(sesion: SesionRLS) -> PrepararObraNueva:
    return PrepararObraNueva(arbol=obtener_arbol_de_obra(sesion), generar=obtener_generar_obra(sesion))


def obtener_cambio_de_unidad(sesion: SesionRLS) -> CambioDeUnidad:
    return CambioDeUnidad(
        arbol=RepositorioArbolSQL(sesion),
        cambios=RepositorioCambioDeUnidadSQL(sesion),
        partes=RepositorioPartesSQL(sesion),
        enlaces=RepositorioEnlacesCuantificacionSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        desviaciones=RepositorioDesviacionesSQL(sesion),
        matrices=RepositorioMatricesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_armar_arbol(sesion: SesionRLS) -> ArmarArbol:
    return ArmarArbol(
        arbol=RepositorioArbolSQL(sesion),
        partes=RepositorioPartesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        tomas=_sincronizador_de_tomas(sesion),
    )


def obtener_confirmar_avance(sesion: SesionRLS) -> ConfirmarAvance:
    return ConfirmarAvance(
        actividades=RepositorioActividadesSQL(sesion),
        confirmaciones=RepositorioConfirmacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_consultar_confirmaciones(sesion: SesionRLS) -> ConsultarConfirmaciones:
    return ConsultarConfirmaciones(
        confirmaciones=RepositorioConfirmacionesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
    )


def obtener_consultar_frentes_de_obra(sesion: SesionRLS) -> ConsultarFrentesDeObra:
    return ConsultarFrentesDeObra(
        cierres=RepositorioCierresDeFrenteSQL(sesion), obras=RepositorioObrasSQL(sesion)
    )


def obtener_solicitar_cierre_de_frente(sesion: SesionRLS) -> SolicitarCierreDeFrente:
    return SolicitarCierreDeFrente(
        cierres=RepositorioCierresDeFrenteSQL(sesion), uow=UnidadDeTrabajoSQL(sesion)
    )


def obtener_aprobar_cierre_de_frente(sesion: SesionRLS) -> AprobarCierreDeFrente:
    return AprobarCierreDeFrente(
        cierres=RepositorioCierresDeFrenteSQL(sesion), uow=UnidadDeTrabajoSQL(sesion)
    )


def obtener_validar_cierre_de_frente(sesion: SesionRLS) -> ValidarCierreDeFrente:
    return ValidarCierreDeFrente(
        cierres=RepositorioCierresDeFrenteSQL(sesion), uow=UnidadDeTrabajoSQL(sesion)
    )


def obtener_rechazar_cierre_de_frente(sesion: SesionRLS) -> RechazarCierreDeFrente:
    return RechazarCierreDeFrente(
        cierres=RepositorioCierresDeFrenteSQL(sesion), uow=UnidadDeTrabajoSQL(sesion)
    )


def obtener_consultar_desviaciones(sesion: SesionRLS) -> ConsultarDesviaciones:
    return ConsultarDesviaciones(
        desviaciones=RepositorioDesviacionesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
    )


def obtener_capturar_causa(sesion: SesionRLS) -> CapturarCausaDeDesviacion:
    return CapturarCausaDeDesviacion(
        desviaciones=RepositorioDesviacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_consultar_comprobaciones(sesion: SesionRLS) -> ConsultarComprobaciones:
    return ConsultarComprobaciones(comprobaciones=RepositorioComprobacionesSQL(sesion))


def obtener_validar_excedente(sesion: SesionRLS) -> ValidarExcedente:
    return ValidarExcedente(
        comprobaciones=RepositorioComprobacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_declarar_perdida_de_excedente(sesion: SesionRLS) -> DeclararPerdidaDeExcedente:
    return DeclararPerdidaDeExcedente(
        comprobaciones=RepositorioComprobacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_aprobar_trazo(sesion: SesionRLS) -> AprobarTrazo:
    return AprobarTrazo(
        trazos=RepositorioTrazosSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_registrar_nota_plano(sesion: SesionRLS) -> RegistrarNotaPlano:
    return RegistrarNotaPlano(
        notas=RepositorioNotasPlanoSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


ConsultarComprobacionesDep = Annotated[
    ConsultarComprobaciones, Depends(obtener_consultar_comprobaciones)
]
ValidarExcedenteDep = Annotated[ValidarExcedente, Depends(obtener_validar_excedente)]
DeclararPerdidaDeExcedenteDep = Annotated[
    DeclararPerdidaDeExcedente, Depends(obtener_declarar_perdida_de_excedente)
]
AprobarTrazoDep = Annotated[AprobarTrazo, Depends(obtener_aprobar_trazo)]
AgregarHuecoDep = Annotated[AgregarHuecoATrazo, Depends(obtener_agregar_hueco)]
EliminarTrazoDep = Annotated[EliminarTrazo, Depends(obtener_eliminar_trazo)]
TransformarTrazosDep = Annotated[TransformarTrazos, Depends(obtener_transformar_trazos)]
QuitarHuecoDep = Annotated[QuitarHueco, Depends(obtener_quitar_hueco)]
ConsultarMatricesDep = Annotated[ConsultarMatrices, Depends(obtener_consultar_matrices)]
ConsultarCuantificacionDep = Annotated[
    ConsultarCuantificacion, Depends(obtener_consultar_cuantificacion)
]
RegistrarPlanoDep = Annotated[RegistrarPlano, Depends(obtener_registrar_plano)]
RegistrarTrazoConEnlacesDep = Annotated[
    RegistrarTrazoConEnlaces, Depends(obtener_registrar_trazo_con_enlaces)
]
ReemplazarEnlaceDep = Annotated[ReemplazarEnlace, Depends(obtener_reemplazar_enlace)]
ConversionDelEnlaceDep = Annotated[ConversionDelEnlace, Depends(obtener_conversion_del_enlace)]
GestionarEnlacesDeHojaDep = Annotated[GestionarEnlacesDeHoja, Depends(obtener_gestionar_enlaces_de_hoja)]
ProponerTrazosDep = Annotated[ProponerTrazos, Depends(obtener_proponer_trazos)]
AceptarPropuestasDep = Annotated[AceptarPropuestas, Depends(obtener_aceptar_propuestas)]
RechazarPropuestasDep = Annotated[RechazarPropuestas, Depends(obtener_rechazar_propuestas)]
CargarSemillaDeConfinadoDep = Annotated[CargarSemillaDeConfinado, Depends(obtener_cargar_semilla_de_confinado)]
GestionarElementosParametricosDep = Annotated[
    GestionarElementosParametricos, Depends(obtener_gestionar_elementos_parametricos)
]
GestionarInsumosDeElementoDep = Annotated[
    GestionarInsumosDeElemento, Depends(obtener_gestionar_insumos_de_elemento)
]
GestionarPropuestasDeEstructuraDep = Annotated[
    GestionarPropuestasDeEstructura, Depends(obtener_gestionar_propuestas_de_estructura)
]
GestionarPropuestasDeBastonDep = Annotated[
    GestionarPropuestasDeBaston, Depends(obtener_gestionar_propuestas_de_baston)
]
GestionarPropuestasDeSillarDep = Annotated[
    GestionarPropuestasDeSillar, Depends(obtener_gestionar_propuestas_de_sillar)
]
GestionarPropuestasDeTabiqueDep = Annotated[
    GestionarPropuestasDeTabique, Depends(obtener_gestionar_propuestas_de_tabique)
]
ActualizarApuDesdeElementoDep = Annotated[
    ActualizarApuDesdeElemento, Depends(obtener_actualizar_apu_desde_elemento)
]
AutorizarElementosDep = Annotated[AutorizarElementos, Depends(obtener_autorizar_elementos)]
GestionarCorreccionesDeCatalogoDep = Annotated[
    GestionarCorreccionesDeCatalogo, Depends(obtener_gestionar_correcciones_de_catalogo)
]
GestionarNumeroDeNivelDep = Annotated[GestionarNumeroDeNivel, Depends(obtener_gestionar_numero_de_nivel)]
LeerCapasDeLaObraDep = Annotated[LeerCapasDeLaObra, Depends(obtener_leer_capas_de_la_obra)]
GestionarDriversDep = Annotated[GestionarDrivers, Depends(obtener_gestionar_drivers)]
DriversDeObraDep = Annotated[DriversDeObraPerezosos, Depends(obtener_drivers_de_obra)]
GestionarConceptosDeElementoDep = Annotated[
    GestionarConceptosDeElemento, Depends(obtener_gestionar_conceptos_de_elemento)
]
RastroDeArtefactosDep = Annotated[RastroDeArtefactos, Depends(obtener_rastro_de_artefactos)]
GestionarVanosDep = Annotated[GestionarVanos, Depends(obtener_gestionar_vanos)]
ColocarElementosDeMuroDep = Annotated[ColocarElementosDeMuro, Depends(obtener_colocar_elementos_de_muro)]
GestionarPlantillasDeMuroDep = Annotated[GestionarPlantillasDeMuro, Depends(obtener_gestionar_plantillas_de_muro)]
GestionarCapasDeAcabadoDep = Annotated[GestionarCapasDeAcabado, Depends(obtener_gestionar_capas_de_acabado)]
CapasDelMuroDep = Annotated[CapasDelMuro, Depends(obtener_capas_del_muro)]
PartidasDeCapaDep = Annotated[PartidasDeCapa, Depends(obtener_partidas_de_capa)]
GestionarZonasDeLosaDep = Annotated[GestionarZonasDeLosa, Depends(obtener_zonas_de_losa_que_rehacen)]
GestionarPropuestasDeLosaDep = Annotated[GestionarPropuestasDeLosa, Depends(obtener_gestionar_propuestas_de_losa)]
GestionarMatrizDeLosaDep = Annotated[GestionarMatrizDeLosa, Depends(obtener_gestionar_matriz_de_losa)]
GestionarPropuestasDeRellenoDep = Annotated[GestionarPropuestasDeRelleno, Depends(obtener_gestionar_propuestas_de_relleno)]
GestionarRellenosDep = Annotated[GestionarRellenos, Depends(obtener_gestionar_rellenos)]
GestionarPropuestasDeEscaleraDep = Annotated[GestionarPropuestasDeEscalera, Depends(obtener_gestionar_propuestas_de_escalera)]
GestionarCimientosDep = Annotated[GestionarCimientos, Depends(obtener_gestionar_cimientos)]
GestionarMurosDeConcretoDep = Annotated[GestionarMurosDeConcreto, Depends(obtener_gestionar_muros_de_concreto)]
GestionarInstalacionesHidrosanitariasDep = Annotated[GestionarInstalacionesHidrosanitarias, Depends(obtener_gestionar_instalaciones_hidrosanitarias)]
GestionarPropuestasDeInstalacionDep = Annotated[GestionarPropuestasDeInstalacion, Depends(obtener_gestionar_propuestas_de_instalacion)]
GestionarInstalacionesElectricasDep = Annotated[GestionarInstalacionesElectricas, Depends(obtener_gestionar_instalaciones_electricas)]
GestionarCircuitosDep = Annotated[GestionarCircuitos, Depends(obtener_gestionar_circuitos)]
GestionarPropuestasDeInstalacionElectricaDep = Annotated[
    GestionarPropuestasDeInstalacionElectrica, Depends(obtener_gestionar_propuestas_de_instalacion_electrica)
]
SalidasEnOtraPartidaDep = Annotated[SalidasEnOtraPartida, Depends(obtener_salidas_en_otra_partida)]
GestionarInstalacionesDeGasDep = Annotated[GestionarInstalacionesDeGas, Depends(obtener_gestionar_instalaciones_de_gas)]
AutotrazoDeInstalacionesDep = Annotated[AutotrazoDeInstalaciones, Depends(obtener_autotrazo_de_instalaciones)]
GestionarAlineacionDeHojasDep = Annotated[GestionarAlineacionDeHojas, Depends(obtener_gestionar_alineacion_de_hojas)]
GestionarApoyoDeHojasDep = Annotated[GestionarApoyoDeHojas, Depends(obtener_gestionar_apoyo_de_hojas)]
GestionarOrigenesDeInstalacionDep = Annotated[GestionarOrigenesDeInstalacion, Depends(obtener_gestionar_origenes_de_instalacion)]
GestionarPropuestasDeInstalacionDeGasDep = Annotated[
    GestionarPropuestasDeInstalacionDeGas, Depends(obtener_gestionar_propuestas_de_instalacion_de_gas)
]
GestionarZapatasCorridasDep = Annotated[GestionarZapatasCorridas, Depends(obtener_gestionar_zapatas_corridas)]
GestionarPropuestasDeZapataCorridaDep = Annotated[
    GestionarPropuestasDeZapataCorrida, Depends(obtener_gestionar_propuestas_de_zapata_corrida)
]
GestionarPropuestasDeMuroDeConcretoDep = Annotated[
    GestionarPropuestasDeMuroDeConcreto, Depends(obtener_gestionar_propuestas_de_muro_de_concreto)
]
GestionarEscalerasDep = Annotated[GestionarEscaleras, Depends(obtener_gestionar_escaleras)]
GestionarEspaciosDep = Annotated[GestionarEspacios, Depends(obtener_gestionar_espacios)]
GestionarTiposDeEspacioDep = Annotated[GestionarTiposDeEspacio, Depends(obtener_gestionar_tipos_de_espacio)]
GestionarAcabadosDeEspacioDep = Annotated[GestionarAcabadosDeEspacio, Depends(obtener_gestionar_acabados_de_espacio)]
GestionarNivelesDeObraDep = Annotated[GestionarNivelesDeObra, Depends(obtener_gestionar_niveles_de_obra)]
GestionarNivelesDePisoATechoDep = Annotated[GestionarNivelesDePisoATecho, Depends(obtener_gestionar_niveles_de_piso_a_techo)]
GestionarCastillosDeLaRedDep = Annotated[GestionarCastillosDeLaRed, Depends(obtener_gestionar_castillos_de_la_red)]
GestionarRecintosDep = Annotated[GestionarRecintos, Depends(obtener_gestionar_recintos)]
ArmarLaminasDep = Annotated[ArmarLaminas, Depends(obtener_armar_laminas)]
GestionarSubzonasDeEspacioDep = Annotated[GestionarSubzonasDeEspacio, Depends(obtener_gestionar_subzonas_de_espacio)]
GestionarCancelesDeBanoDep = Annotated[GestionarCancelesDeBano, Depends(obtener_gestionar_canceles_de_bano)]
GestionarDomosDep = Annotated[GestionarDomos, Depends(obtener_gestionar_domos)]
GestionarCimentacionDeRedDep = Annotated[GestionarCimentacionDeRed, Depends(obtener_gestionar_cimentacion_de_red)]
GestionarRedDeMurosDep = Annotated[GestionarRedDeMuros, Depends(obtener_gestionar_red_de_muros)]
GestionarEspaciosDePrototipoDep = Annotated[GestionarEspaciosDePrototipo, Depends(obtener_gestionar_espacios_de_prototipo)]
HerenciaDeEspaciosDep = Annotated[HerenciaDeEspacios, Depends(obtener_herencia_de_espacios)]
GestionarVersionesDePrototipoDep = Annotated[GestionarVersionesDePrototipo, Depends(obtener_gestionar_versiones_de_prototipo)]
VersionDeLaObraDep = Annotated[VersionDeLaObra, Depends(obtener_version_de_la_obra)]
CrearDisenoDePrototipoDep = Annotated[CrearDisenoDePrototipo, Depends(obtener_crear_diseno_de_prototipo)]
ConsultarDisenoDePrototipoDep = Annotated[ConsultarDisenoDePrototipo, Depends(obtener_consultar_diseno_de_prototipo)]
PublicarDisenoDePrototipoDep = Annotated[PublicarDisenoDePrototipo, Depends(obtener_publicar_diseno_de_prototipo)]
ConsultarFachadaPorBandasDep = Annotated[ConsultarFachadaPorBandas, Depends(obtener_consultar_fachada_por_bandas)]
AplicarZonaAlMuroDep = Annotated[AplicarZonaAlMuro, Depends(obtener_aplicar_zona_al_muro)]
MatrizQueCuentaDep = Annotated[MatrizQueCuenta, Depends(obtener_matriz_que_cuenta)]
PrepararObraNuevaDep = Annotated[PrepararObraNueva, Depends(obtener_preparar_obra_nueva)]
ArbolDeObraDep = Annotated[ArbolDeObra, Depends(obtener_arbol_de_obra)]
CatalogoGuiaDep = Annotated[CatalogoGuia, Depends(obtener_catalogo_guia)]
CatalogosDeArtefactoDep = Annotated[CatalogosDeArtefacto, Depends(obtener_catalogos_de_artefacto)]
CambioDeUnidadDep = Annotated[CambioDeUnidad, Depends(obtener_cambio_de_unidad)]
ArmarArbolDep = Annotated[ArmarArbol, Depends(obtener_armar_arbol)]
TraerTrazoDep = Annotated[TraerTrazoAOtraVersion, Depends(obtener_traer_trazo)]
CalibrarEscalaDePlanoDep = Annotated[
    CalibrarEscalaDePlano, Depends(obtener_calibrar_escala)
]
GestionarElementosDep = Annotated[GestionarElementos, Depends(obtener_gestionar_elementos)]
GestionarMedicionesDep = Annotated[GestionarMediciones, Depends(obtener_gestionar_mediciones)]
FijarVistaDePlanoDep = Annotated[FijarVistaDePlano, Depends(obtener_fijar_vista)]
RegistrarNotaPlanoDep = Annotated[
    RegistrarNotaPlano, Depends(obtener_registrar_nota_plano)
]


# --- Cola de trabajos (§12.2, §11.2 "job") -------------------------------


def obtener_cola_de_trabajos() -> ColaDeTrabajos:
    """No depende de la sesión: la cola es Redis, no Postgres. El contexto
    RLS viaja en el payload del trabajo (`adapters/export/trabajos.py`)."""
    return ColaDeTrabajos()


ColaDeTrabajosDep = Annotated[ColaDeTrabajos, Depends(obtener_cola_de_trabajos)]


# --- Proyecto · Obra (§11.2) --------------------------------------------


def obtener_crear_proyecto(sesion: SesionRLS) -> CrearProyecto:
    return CrearProyecto(
        proyectos=RepositorioProyectosSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_crear_cluster(sesion: SesionRLS) -> CrearCluster:
    return CrearCluster(
        clusters=RepositorioClustersSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_crear_prototipo(sesion: SesionRLS) -> CrearPrototipo:
    return CrearPrototipo(
        prototipos=RepositorioPrototiposSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_editar_niveles_y_recamaras(sesion: SesionRLS) -> EditarNivelesYRecamaras:
    return EditarNivelesYRecamaras(
        prototipos=RepositorioPrototiposSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


EditarNivelesYRecamarasDep = Annotated[
    EditarNivelesYRecamaras, Depends(obtener_editar_niveles_y_recamaras)
]
CrearProyectoDep = Annotated[CrearProyecto, Depends(obtener_crear_proyecto)]
CrearClusterDep = Annotated[CrearCluster, Depends(obtener_crear_cluster)]
CrearPrototipoDep = Annotated[CrearPrototipo, Depends(obtener_crear_prototipo)]


def obtener_crear_obra(sesion: SesionRLS) -> CrearObra:
    return CrearObra(
        obras=RepositorioObrasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_crear_obras_en_lote(sesion: SesionRLS) -> CrearObrasEnLote:
    return CrearObrasEnLote(
        obras=RepositorioObrasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_actualizar_obra(sesion: SesionRLS) -> ActualizarObra:
    return ActualizarObra(
        obras=RepositorioObrasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_generar_obra(sesion: SesionRLS) -> GenerarObraDesdePrototipo:
    return GenerarObraDesdePrototipo(
        obras=RepositorioObrasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_revertir_generacion(sesion: SesionRLS) -> RevertirGeneracionDeObra:
    return RevertirGeneracionDeObra(
        obras=RepositorioObrasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


RevertirGeneracionDeObraDep = Annotated[
    RevertirGeneracionDeObra, Depends(obtener_revertir_generacion)
]


# --- Catálogos · APU (§11.2) ---------------------------------------------


def obtener_crear_unidad(sesion: SesionRLS) -> CrearUnidad:
    return CrearUnidad(
        unidades=RepositorioUnidadesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_crear_familia(sesion: SesionRLS) -> CrearFamilia:
    return CrearFamilia(
        familias=RepositorioFamiliasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_crear_cuadrilla(sesion: SesionRLS) -> CrearCuadrilla:
    return CrearCuadrilla(
        cuadrillas=RepositorioCuadrillasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_eliminar_version_de_cuadrilla(sesion: SesionRLS) -> EliminarVersionDeCuadrilla:
    return EliminarVersionDeCuadrilla(
        cuadrillas=RepositorioCuadrillasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_eliminar_version_de_cpu(sesion: SesionRLS) -> EliminarVersionDeCPU:
    return EliminarVersionDeCPU(
        conceptos=RepositorioConceptosSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_crear_insumo(sesion: SesionRLS) -> CrearInsumo:
    """Sirve a `POST /insumos` y a `POST /materiales`: `Material` es un
    `Insumo` con `tipo='material'` (§7.3)."""
    return CrearInsumo(
        insumos=RepositorioInsumosSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_crear_concepto(sesion: SesionRLS) -> CrearConcepto:
    return CrearConcepto(
        conceptos=RepositorioConceptosSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_crear_contratista(sesion: SesionRLS) -> CrearContratista:
    return CrearContratista(
        contratistas=RepositorioContratistasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_explotar_concepto(sesion: SesionRLS) -> ExplotarConcepto:
    return ExplotarConcepto(conceptos=RepositorioConceptosSQL(sesion))


def obtener_cpu(sesion: SesionRLS) -> ObtenerCPU:
    return ObtenerCPU(conceptos=RepositorioConceptosSQL(sesion))


def obtener_publicar_version_cpu(sesion: SesionRLS) -> PublicarVersionCPU:
    return PublicarVersionCPU(
        conceptos=RepositorioConceptosSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


CrearUnidadDep = Annotated[CrearUnidad, Depends(obtener_crear_unidad)]
CrearFamiliaDep = Annotated[CrearFamilia, Depends(obtener_crear_familia)]
CrearCuadrillaDep = Annotated[CrearCuadrilla, Depends(obtener_crear_cuadrilla)]
EliminarVersionDeCuadrillaDep = Annotated[
    EliminarVersionDeCuadrilla, Depends(obtener_eliminar_version_de_cuadrilla)
]
EliminarVersionDeCPUDep = Annotated[
    EliminarVersionDeCPU, Depends(obtener_eliminar_version_de_cpu)
]
CrearInsumoDep = Annotated[CrearInsumo, Depends(obtener_crear_insumo)]
CrearConceptoDep = Annotated[CrearConcepto, Depends(obtener_crear_concepto)]
CrearContratistaDep = Annotated[CrearContratista, Depends(obtener_crear_contratista)]
ExplotarConceptoDep = Annotated[ExplotarConcepto, Depends(obtener_explotar_concepto)]
ObtenerCPUDep = Annotated[ObtenerCPU, Depends(obtener_cpu)]
PublicarVersionCPUDep = Annotated[
    PublicarVersionCPU, Depends(obtener_publicar_version_cpu)
]


# --- Ensambles paramétricos (skill erp-parametrico, §11.2) ----------------


def obtener_explotar_ensamble(sesion: SesionRLS) -> ExplotarEnsamble:
    return ExplotarEnsamble(
        ensambles=RepositorioEnsamblesSQL(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
    )


def obtener_extraer_ensamble(sesion: SesionRLS) -> ExtraerEnsamble:
    return ExtraerEnsamble(
        ensambles=RepositorioEnsamblesSQL(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_generar_desde_ensamble(sesion: SesionRLS) -> GenerarDesdeEnsamble:
    return GenerarDesdeEnsamble(
        ensambles=RepositorioEnsamblesSQL(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
        generacion=RepositorioGeneracionDePresupuestoSQL(sesion),
        prototipos=RepositorioPrototiposSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_resolver_pendientes_de_generacion(
    sesion: SesionRLS,
) -> ResolverPendientesDeGeneracion:
    return ResolverPendientesDeGeneracion(
        ensambles=RepositorioEnsamblesSQL(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
        generacion=RepositorioGeneracionDePresupuestoSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_declarar_cohorte(sesion: SesionRLS) -> DeclararCohorte:
    return DeclararCohorte(
        ensambles=RepositorioEnsamblesSQL(sesion),
        prototipos=RepositorioPrototiposSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_retirar_de_cohorte(sesion: SesionRLS) -> RetirarDeCohorte:
    return RetirarDeCohorte(
        ensambles=RepositorioEnsamblesSQL(sesion), uow=UnidadDeTrabajoSQL(sesion)
    )


def obtener_proponer_tasa(sesion: SesionRLS) -> ProponerTasa:
    return ProponerTasa(
        ensambles=RepositorioEnsamblesSQL(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
    )


def obtener_publicar_tasa(sesion: SesionRLS) -> PublicarTasa:
    return PublicarTasa(
        ensambles=RepositorioEnsamblesSQL(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


ExplotarEnsambleDep = Annotated[ExplotarEnsamble, Depends(obtener_explotar_ensamble)]
ExtraerEnsambleDep = Annotated[ExtraerEnsamble, Depends(obtener_extraer_ensamble)]
GenerarDesdeEnsambleDep = Annotated[
    GenerarDesdeEnsamble, Depends(obtener_generar_desde_ensamble)
]
ResolverPendientesDeGeneracionDep = Annotated[
    ResolverPendientesDeGeneracion, Depends(obtener_resolver_pendientes_de_generacion)
]
DeclararCohorteDep = Annotated[DeclararCohorte, Depends(obtener_declarar_cohorte)]
RetirarDeCohorteDep = Annotated[RetirarDeCohorte, Depends(obtener_retirar_de_cohorte)]
ProponerTasaDep = Annotated[ProponerTasa, Depends(obtener_proponer_tasa)]
PublicarTasaDep = Annotated[PublicarTasa, Depends(obtener_publicar_tasa)]


# --- Insumos programados (§11.2) -----------------------------------------


def obtener_consultar_insumos_programados(
    sesion: SesionRLS,
) -> ConsultarInsumosProgramados:
    return ConsultarInsumosProgramados(
        actividades=RepositorioActividadesSQL(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
        insumos=RepositorioInsumosSQL(sesion),
        unidades=RepositorioUnidadesSQL(sesion),
        calendario=RepositorioCalendarioSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        presupuestos=RepositorioPresupuestosSQL(sesion),
        materiales=RepositorioMaterialesSQL(sesion),
        nodos=RepositorioPrototipoNodoSQL(sesion),
        # Las fechas del CPM no se persisten (`guardar_resultado_cpm`), así que
        # la ventana de cada actividad se pide fresca a la ruta crítica.
        ruta=obtener_consultar_ruta_critica(sesion),
    )


ConsultarInsumosProgramadosDep = Annotated[
    ConsultarInsumosProgramados, Depends(obtener_consultar_insumos_programados)
]


# --- Planeación por obra (§8.3, §11.3) ------------------------------------


def obtener_consultar_planeacion(sesion: SesionRLS) -> ConsultarPlaneacion:
    return ConsultarPlaneacion(
        insumos=obtener_consultar_insumos_programados(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        planeacion=RepositorioPlaneacionSQL(sesion),
        frentes=RepositorioFrentesSQL(sesion),
        # El segundo eje (0047): con qué oficio se parte un frente que solo,
        # entero, es demasiado grueso para contratar.
        especialidades=RepositorioEspecialidadesSQL(sesion),
    )


def obtener_solicitar_control_de_cambio(
    sesion: SesionRLS,
) -> SolicitarControlDeCambio:
    return SolicitarControlDeCambio(
        controles=RepositorioControlCambioSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_resolver_control_de_cambio(sesion: SesionRLS) -> ResolverControlDeCambio:
    return ResolverControlDeCambio(
        controles=RepositorioControlCambioSQL(sesion),
        # Autorizar puede crear actividades —un trabajo fuera de catálogo, o la
        # nueva de una sustitución—, así que necesita el repo que las da de alta.
        actividades=RepositorioActividadesSQL(sesion),
        # Lo que viene del catálogo nace con su CPU vigente.
        obras=RepositorioObrasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def _bus_de_solicitud_de_cambio(sesion: SesionRLS, ctx: ContextoActual) -> BusEnProceso:
    """Enviada → control de obra; resuelta → residente y supervisor. Correo, push y el
    aviso en vivo, con el mismo cableado que `_bus_de_estimacion`."""
    notificar = NotificarSolicitudDeCambio(
        solicitudes=RepositorioSolicitudCambioSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        usuarios=RepositorioUsuariosSQL(sesion),
        correo=ClienteResend(),
        push=ClienteExpoPush(),
    )

    async def _enviada(evento: SolicitudDeCambioEnviada) -> None:
        await notificar.enviada(evento)

    async def _resuelta(evento: SolicitudDeCambioResuelta) -> None:
        await notificar.resuelta(evento)

    bus = BusEnProceso()
    bus.suscribir(SolicitudDeCambioEnviada, _enviada)
    bus.suscribir(SolicitudDeCambioResuelta, _resuelta)
    return suscribir_avisos(bus, ctx=ctx, canal=canal_de_avisos)


def bus_de_precios(sesion: SesionRLS, ctx: ContextoActual) -> BusEnProceso:
    """Precio pedido, por autorizar, devuelto y resuelto: a quién le toca y a quién le contesta (0228)."""
    notificar = NotificarPrecios(
        precios=RepositorioHojasSQL(sesion), usuarios=RepositorioUsuariosSQL(sesion), correo=ClienteResend(), push=ClienteExpoPush(),
        uow=UnidadDeTrabajoSQL(sesion),
    )

    async def _pedidos(evento: PreciosPedidos) -> None:
        await notificar.pedidos(evento)

    async def _por_autorizar(evento: PrecioPorAutorizar) -> None:
        await notificar.por_autorizar(evento)

    async def _devuelto(evento: PrecioDevuelto) -> None:
        await notificar.devuelto(evento)

    async def _resueltos(evento: PreciosResueltos) -> None:
        await notificar.resueltos(evento)

    # El aviso en vivo va primero: el cambio ya está escrito y no tiene por qué esperar al correo.
    bus = suscribir_avisos(BusEnProceso(), ctx=ctx, canal=canal_de_avisos)
    bus.suscribir(PreciosPedidos, _pedidos)
    bus.suscribir(PrecioPorAutorizar, _por_autorizar)
    bus.suscribir(PrecioDevuelto, _devuelto)
    bus.suscribir(PreciosResueltos, _resueltos)
    return bus


async def _avisar_precios_resueltos(sesion: SesionRLS, ctx: ContextoActual) -> AsyncIterator[None]:
    yield
    await bus_de_precios(sesion, ctx).publicar(PreciosResueltos(ctx.usuario_id))


AVISA_PRECIOS = Depends(_avisar_precios_resueltos)
"""Para toda ruta que pueda poner un precio en vigor o contestar una solicitud: si termina bien, quien lo pidió se entera. Una ruta que
lo olvide no pierde el aviso, solo lo retrasa: sale con la siguiente."""


def obtener_solicitar_cambio_de_obra(
    sesion: SesionRLS, ctx: ContextoActual
) -> SolicitarCambioDeObra:
    return SolicitarCambioDeObra(
        eventos=_bus_de_solicitud_de_cambio(sesion, ctx),
        solicitudes=RepositorioSolicitudCambioSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_resolver_solicitud_de_cambio(
    sesion: SesionRLS, ctx: ContextoActual
) -> ResolverSolicitudDeCambio:
    return ResolverSolicitudDeCambio(
        eventos=_bus_de_solicitud_de_cambio(sesion, ctx),
        solicitudes=RepositorioSolicitudCambioSQL(sesion),
        controles=RepositorioControlCambioSQL(sesion),
        # Autorizar abre un control de cambio por tipo y los resuelve con el
        # caso de uso de siempre, en la misma transacción.
        resolver_control=obtener_resolver_control_de_cambio(sesion),
        # Una línea de ampliación autorizada da de alta su nivel o su etapa en esta misma transacción (S5).
        ampliaciones=DarDeAltaAmpliaciones(
            ampliaciones=RepositorioAmpliacionesSQL(sesion), tomas=_sincronizador_de_tomas(sesion)
        ),
        uow=UnidadDeTrabajoSQL(sesion),
        # S4: al autorizar se calcula la ingeniería de lo adicional para compras.
        ingenieria=_calculo_de_ingenieria(sesion),
    )


def _calculo_de_ingenieria(sesion: SesionRLS) -> CalcularIngenieriaDeSolicitud:
    return CalcularIngenieriaDeSolicitud(
        solicitudes=RepositorioSolicitudCambioSQL(sesion),
        ingenieria=RepositorioIngenieriaDeSolicitudSQL(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
    )


def obtener_recalcular_ingenieria(sesion: SesionRLS) -> RecalcularIngenieriaDeSolicitud:
    return RecalcularIngenieriaDeSolicitud(
        calculo=_calculo_de_ingenieria(sesion), uow=UnidadDeTrabajoSQL(sesion)
    )


def obtener_consultar_ingenieria(sesion: SesionRLS) -> ConsultarIngenieriaDeSolicitud:
    return ConsultarIngenieriaDeSolicitud(
        solicitudes=RepositorioSolicitudCambioSQL(sesion),
        ingenieria=RepositorioIngenieriaDeSolicitudSQL(sesion),
    )


def obtener_fijar_proveedor(sesion: SesionRLS) -> FijarProveedorDeInsumo:
    return FijarProveedorDeInsumo(
        ingenieria=RepositorioIngenieriaDeSolicitudSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_precio_m2_de_la_obra(sesion: SesionRLS) -> GestionarPrecioM2DeLaObra:
    return GestionarPrecioM2DeLaObra(ampliaciones=RepositorioAmpliacionesSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


def obtener_precio_m2_de_la_organizacion(sesion: SesionRLS) -> GestionarPrecioM2DeLaOrganizacion:
    return GestionarPrecioM2DeLaOrganizacion(
        ampliaciones=RepositorioAmpliacionesSQL(sesion),
        configuracion=RepositorioConfiguracionSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_marcar_en_solicitud(sesion: SesionRLS) -> MarcarEnSolicitud:
    return MarcarEnSolicitud(solicitudes=RepositorioSolicitudEnPlanoSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


def obtener_quitar_marca_de_solicitud(sesion: SesionRLS) -> QuitarMarcaDeSolicitud:
    return QuitarMarcaDeSolicitud(solicitudes=RepositorioSolicitudEnPlanoSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


def obtener_actualizar_borrador_de_solicitud(sesion: SesionRLS) -> ActualizarBorradorDeSolicitud:
    return ActualizarBorradorDeSolicitud(solicitudes=RepositorioSolicitudEnPlanoSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


def obtener_enviar_borrador_de_solicitud(sesion: SesionRLS, ctx: ContextoActual) -> EnviarBorradorDeSolicitud:
    return EnviarBorradorDeSolicitud(
        solicitudes=RepositorioSolicitudEnPlanoSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        eventos=_bus_de_solicitud_de_cambio(sesion, ctx),
    )


def obtener_descartar_borrador_de_solicitud(sesion: SesionRLS) -> DescartarBorradorDeSolicitud:
    return DescartarBorradorDeSolicitud(solicitudes=RepositorioSolicitudEnPlanoSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


def obtener_consultar_solicitud_en_plano(sesion: SesionRLS) -> ConsultarSolicitudEnPlano:
    return ConsultarSolicitudEnPlano(solicitudes=RepositorioSolicitudEnPlanoSQL(sesion))


def obtener_asignar_frente_de_obra(sesion: SesionRLS) -> AsignarFrenteDeObra:
    return AsignarFrenteDeObra(
        planeacion=RepositorioPlaneacionSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


ConsultarPlaneacionDep = Annotated[
    ConsultarPlaneacion, Depends(obtener_consultar_planeacion)
]
SolicitarControlDeCambioDep = Annotated[
    SolicitarControlDeCambio, Depends(obtener_solicitar_control_de_cambio)
]
ResolverControlDeCambioDep = Annotated[
    ResolverControlDeCambio, Depends(obtener_resolver_control_de_cambio)
]
SolicitarCambioDeObraDep = Annotated[
    SolicitarCambioDeObra, Depends(obtener_solicitar_cambio_de_obra)
]
ResolverSolicitudDeCambioDep = Annotated[
    ResolverSolicitudDeCambio, Depends(obtener_resolver_solicitud_de_cambio)
]
PrecioM2DeLaObraDep = Annotated[GestionarPrecioM2DeLaObra, Depends(obtener_precio_m2_de_la_obra)]
PrecioM2DeLaOrganizacionDep = Annotated[
    GestionarPrecioM2DeLaOrganizacion, Depends(obtener_precio_m2_de_la_organizacion)
]
RecalcularIngenieriaDep = Annotated[
    RecalcularIngenieriaDeSolicitud, Depends(obtener_recalcular_ingenieria)
]
ConsultarIngenieriaDep = Annotated[
    ConsultarIngenieriaDeSolicitud, Depends(obtener_consultar_ingenieria)
]
FijarProveedorDeInsumoDep = Annotated[FijarProveedorDeInsumo, Depends(obtener_fijar_proveedor)]
MarcarEnSolicitudDep = Annotated[MarcarEnSolicitud, Depends(obtener_marcar_en_solicitud)]
QuitarMarcaDeSolicitudDep = Annotated[QuitarMarcaDeSolicitud, Depends(obtener_quitar_marca_de_solicitud)]
ActualizarBorradorDeSolicitudDep = Annotated[ActualizarBorradorDeSolicitud, Depends(obtener_actualizar_borrador_de_solicitud)]
EnviarBorradorDeSolicitudDep = Annotated[EnviarBorradorDeSolicitud, Depends(obtener_enviar_borrador_de_solicitud)]
DescartarBorradorDeSolicitudDep = Annotated[DescartarBorradorDeSolicitud, Depends(obtener_descartar_borrador_de_solicitud)]
ConsultarSolicitudEnPlanoDep = Annotated[ConsultarSolicitudEnPlano, Depends(obtener_consultar_solicitud_en_plano)]
AsignarFrenteDeObraDep = Annotated[
    AsignarFrenteDeObra, Depends(obtener_asignar_frente_de_obra)
]


# --- Programación · CPM (§11.2) ------------------------------------------


def obtener_crear_programa_base(sesion: SesionRLS) -> CrearProgramaBase:
    return CrearProgramaBase(
        programas=RepositorioProgramasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_consultar_ruta_critica(sesion: SesionRLS) -> ConsultarRutaCritica:
    return ConsultarRutaCritica(
        actividades=RepositorioActividadesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        programas=RepositorioProgramasSQL(sesion),
    )


def obtener_recalcular_ruta_critica(sesion: SesionRLS) -> RecalcularRutaCritica:
    return RecalcularRutaCritica(
        actividades=RepositorioActividadesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        programas=RepositorioProgramasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_instanciar_programa(sesion: SesionRLS) -> InstanciarProgramaObra:
    return InstanciarProgramaObra(
        actividades=RepositorioActividadesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        programas=RepositorioProgramasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_replicar_programa(sesion: SesionRLS) -> ReplicarProgramaEnObras:
    """La replicación masiva se arma **sobre** la instanciación individual, no
    al lado: es la misma operación repetida, y montarla sobre el caso de uso ya
    probado es lo que garantiza que una obra del lote quede exactamente igual
    que si se hubiera instanciado a mano (§11.2)."""
    return ReplicarProgramaEnObras(
        instanciar=obtener_instanciar_programa(sesion),
        obras=RepositorioObrasSQL(sesion),
        programas=RepositorioProgramasSQL(sesion),
    )


def obtener_consultar_arbol_programa(sesion: SesionRLS) -> ConsultarArbolPrograma:
    """El Gantt jerárquico (§7.4). Mismos repos que la ruta crítica: las barras
    resumen se derivan de las mismas actividades, no de una tabla propia."""
    return ConsultarArbolPrograma(
        actividades=RepositorioActividadesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        programas=RepositorioProgramasSQL(sesion),
    )


def obtener_programar_nodo(sesion: SesionRLS) -> ProgramarNodoDelArbol:
    return ProgramarNodoDelArbol(
        actividades=RepositorioActividadesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        programas=RepositorioProgramasSQL(sesion),
        ediciones=RepositorioEdicionesDeProgramaSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_editar_programacion(sesion: SesionRLS) -> EditarProgramacionActividad:
    return EditarProgramacionActividad(
        actividades=RepositorioActividadesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        programas=RepositorioProgramasSQL(sesion),
        ediciones=RepositorioEdicionesDeProgramaSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_iniciar_obra(sesion: SesionRLS) -> IniciarObra:
    return IniciarObra(
        actividades=RepositorioActividadesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        programas=RepositorioProgramasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_consultar_ediciones_de_programa(
    sesion: SesionRLS,
) -> ConsultarEdicionesDePrograma:
    return ConsultarEdicionesDePrograma(
        obras=RepositorioObrasSQL(sesion),
        ediciones=RepositorioEdicionesDeProgramaSQL(sesion),
    )


def _bus_de_reprogramacion(sesion: SesionRLS, ctx: ContextoActual) -> BusEnProceso:
    """`ReprogramacionAplicada` y `ReprogramacionObservada` → avisar (D-533): correo +
    push, y el aviso en vivo. Mismo cableado que `_bus_de_estimacion`."""
    notificar = NotificarReprogramacion(
        reprogramaciones=RepositorioReprogramacionesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        usuarios=RepositorioUsuariosSQL(sesion),
        correo=ClienteResend(),
        push=ClienteExpoPush(),
    )

    async def _avisar_aplicada(evento: ReprogramacionAplicada) -> None:
        await notificar.aplicada(evento)

    async def _avisar_observada(evento: ReprogramacionObservada) -> None:
        await notificar.observada(evento)

    bus = BusEnProceso()
    bus.suscribir(ReprogramacionAplicada, _avisar_aplicada)
    bus.suscribir(ReprogramacionObservada, _avisar_observada)
    return suscribir_avisos(bus, ctx=ctx, canal=canal_de_avisos)


def obtener_consultar_reprogramaciones(sesion: SesionRLS) -> ConsultarReprogramaciones:
    return ConsultarReprogramaciones(
        reprogramaciones=RepositorioReprogramacionesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
    )


def obtener_proponer_reprogramacion(sesion: SesionRLS) -> ProponerReprogramacion:
    return ProponerReprogramacion(
        reprogramaciones=RepositorioReprogramacionesSQL(sesion),
        actividades=RepositorioActividadesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_revisar_reprogramacion(sesion: SesionRLS) -> RevisarReprogramacion:
    return RevisarReprogramacion(
        reprogramaciones=RepositorioReprogramacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_validar_reprogramacion(sesion: SesionRLS) -> ValidarReprogramacion:
    return ValidarReprogramacion(
        reprogramaciones=RepositorioReprogramacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_rechazar_reprogramacion(sesion: SesionRLS) -> RechazarReprogramacion:
    return RechazarReprogramacion(
        reprogramaciones=RepositorioReprogramacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_observar_reprogramacion(
    sesion: SesionRLS, ctx: ContextoActual
) -> ObservarReprogramacion:
    return ObservarReprogramacion(
        reprogramaciones=RepositorioReprogramacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        eventos=_bus_de_reprogramacion(sesion, ctx),
    )


def obtener_aplicar_reprogramacion(
    sesion: SesionRLS, ctx: ContextoActual
) -> AplicarReprogramacion:
    return AplicarReprogramacion(
        reprogramaciones=RepositorioReprogramacionesSQL(sesion),
        editar=obtener_editar_programacion(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        eventos=_bus_de_reprogramacion(sesion, ctx),
    )


def obtener_consultar_partes(sesion: SesionRLS) -> ConsultarPartes:
    return ConsultarPartes(
        partes=RepositorioPartesSQL(sesion), obras=RepositorioObrasSQL(sesion)
    )


def obtener_consultar_carga_de_partes(sesion: SesionRLS) -> ConsultarCargaDePartes:
    return ConsultarCargaDePartes(
        partes=RepositorioPartesSQL(sesion), obras=RepositorioObrasSQL(sesion)
    )


def obtener_crear_obra_desde_catalogo_base(sesion: SesionRLS) -> CrearObraDesdeCatalogoBase:
    return CrearObraDesdeCatalogoBase(
        obras=RepositorioObrasSQL(sesion),
        clusters=RepositorioClustersSQL(sesion),
        prototipos=RepositorioPrototiposSQL(sesion),
        prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
        partes=RepositorioPartesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_crear_obra_desde_cero(sesion: SesionRLS) -> CrearObraDesdeCero:
    return CrearObraDesdeCero(
        obras=RepositorioObrasSQL(sesion),
        clusters=RepositorioClustersSQL(sesion),
        prototipos=RepositorioPrototiposSQL(sesion),
        partes=RepositorioPartesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_consultar_valuacion(sesion: SesionRLS) -> ConsultarValuacion:
    return ConsultarValuacion(
        partes=RepositorioPartesSQL(sesion), obras=RepositorioObrasSQL(sesion)
    )


def obtener_redisenar_parte(sesion: SesionRLS, ctx: ContextoActual) -> RedisenarParte:
    return RedisenarParte(
        partes=RepositorioPartesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        explotar=ExplotarEnsamble(
            ensambles=RepositorioEnsamblesSQL(sesion), conceptos=RepositorioConceptosSQL(sesion)
        ),
        uow=UnidadDeTrabajoSQL(sesion),
        eventos=_bus_de_partes(sesion, ctx),
    )


def obtener_cotizar_lo_modificado(sesion: SesionRLS) -> CotizarLoModificado:
    return CotizarLoModificado(
        partes=RepositorioPartesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        configuracion=RepositorioConfiguracionSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_consultar_cotizaciones(sesion: SesionRLS) -> ConsultarCotizaciones:
    return ConsultarCotizaciones(
        partes=RepositorioPartesSQL(sesion), obras=RepositorioObrasSQL(sesion)
    )


def obtener_responder_cotizacion(sesion: SesionRLS) -> ResponderCotizacion:
    return ResponderCotizacion(partes=RepositorioPartesSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


def obtener_consultar_catalogos_base(sesion: SesionRLS) -> ConsultarCatalogosBase:
    return ConsultarCatalogosBase(partes=RepositorioPartesSQL(sesion))


def obtener_modificar_actividad(sesion: SesionRLS, ctx: ContextoActual) -> ModificarActividad:
    return ModificarActividad(
        partes=RepositorioPartesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        eventos=_bus_de_partes(sesion, ctx),
    )


def obtener_agregar_actividad_nueva(sesion: SesionRLS, ctx: ContextoActual) -> AgregarActividadNueva:
    return AgregarActividadNueva(
        partes=RepositorioPartesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        eventos=_bus_de_partes(sesion, ctx),
    )


def obtener_gestionar_matrices_de_concepto(sesion: SesionRLS) -> GestionarMatricesDeConcepto:
    return GestionarMatricesDeConcepto(
        conceptos=RepositorioConceptosSQL(sesion), uow=UnidadDeTrabajoSQL(sesion)
    )


def obtener_consultar_modificaciones(sesion: SesionRLS) -> ConsultarModificaciones:
    return ConsultarModificaciones(
        partes=RepositorioPartesSQL(sesion), obras=RepositorioObrasSQL(sesion)
    )


def obtener_marcar_parte_independiente(sesion: SesionRLS) -> MarcarParteIndependiente:
    return MarcarParteIndependiente(
        partes=RepositorioPartesSQL(sesion), uow=UnidadDeTrabajoSQL(sesion)
    )


def obtener_fijar_plantas_de_obra(sesion: SesionRLS) -> FijarPlantasDeObra:
    return FijarPlantasDeObra(partes=RepositorioPartesSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


def obtener_fijar_plantas_de_prototipo(sesion: SesionRLS) -> FijarPlantasDePrototipo:
    return FijarPlantasDePrototipo(
        partes=RepositorioPartesSQL(sesion), uow=UnidadDeTrabajoSQL(sesion)
    )


def _bus_de_partes(sesion: SesionRLS, ctx: ContextoActual) -> BusEnProceso:
    """`PartesCambiaronDeEstado` → avisar por correo y push a quien da el siguiente paso, y el
    aviso en vivo (D-571, §8.6)."""
    notificar = NotificarPartes(
        partes=RepositorioPartesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        usuarios=RepositorioUsuariosSQL(sesion),
        correo=ClienteResend(),
        push=ClienteExpoPush(),
    )

    async def _avisar(evento: PartesCambiaronDeEstado) -> None:
        await notificar.ejecutar(evento)

    bus = BusEnProceso()
    bus.suscribir(PartesCambiaronDeEstado, _avisar)
    return suscribir_avisos(bus, ctx=ctx, canal=canal_de_avisos)


def obtener_cambiar_estado_de_partes(
    sesion: SesionRLS, ctx: ContextoActual
) -> CambiarEstadoDePartes:
    return CambiarEstadoDePartes(
        partes=RepositorioPartesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        eventos=_bus_de_partes(sesion, ctx),
        aceptacion=_aceptacion_de_las_partes(sesion),
    )


def _aceptacion_de_las_partes(sesion: SesionRLS) -> AceptacionDeLasPartes:
    return AceptacionDeLasPartes(
        partes=RepositorioPartesSQL(sesion),
        aceptacion=RepositorioAceptacionSQL(sesion),
        cuantificacion=obtener_consultar_cuantificacion(sesion),
        arbol=obtener_arbol_de_obra(sesion),
    )


def obtener_consultar_diferencias_de_partes(sesion: SesionRLS) -> ConsultarDiferenciasDePartes:
    return ConsultarDiferenciasDePartes(aceptacion=_aceptacion_de_las_partes(sesion))


def obtener_consultar_aceptaciones_de_partes(sesion: SesionRLS) -> ConsultarAceptacionesDePartes:
    return ConsultarAceptacionesDePartes(aceptacion=RepositorioAceptacionSQL(sesion))


def obtener_consultar_bitacora_de_partes(sesion: SesionRLS) -> ConsultarBitacoraDePartes:
    return ConsultarBitacoraDePartes(
        partes=RepositorioPartesSQL(sesion), obras=RepositorioObrasSQL(sesion)
    )


def obtener_consultar_alertas_de_partes(sesion: SesionRLS) -> ConsultarAlertasDePartes:
    return ConsultarAlertasDePartes(
        partes=RepositorioPartesSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        configuracion=RepositorioConfiguracionSQL(sesion),
    )


def obtener_consultar_arranque(sesion: SesionRLS) -> ConsultarArranque:
    return ConsultarArranque(partes=RepositorioPartesSQL(sesion), obras=RepositorioObrasSQL(sesion))


def obtener_fijar_candado_de_asignar(sesion: SesionRLS) -> FijarCandadoDeAsignar:
    return FijarCandadoDeAsignar(partes=RepositorioPartesSQL(sesion), uow=UnidadDeTrabajoSQL(sesion))


def obtener_consultar_desfase_de_partes(sesion: SesionRLS) -> ConsultarDesfaseDePartes:
    return ConsultarDesfaseDePartes(configuracion=RepositorioConfiguracionSQL(sesion))


def obtener_fijar_desfase_de_partes(sesion: SesionRLS) -> FijarDesfaseDePartes:
    return FijarDesfaseDePartes(
        configuracion=RepositorioConfiguracionSQL(sesion), uow=UnidadDeTrabajoSQL(sesion)
    )


ConsultarAlertasDePartesDep = Annotated[
    ConsultarAlertasDePartes, Depends(obtener_consultar_alertas_de_partes)
]
ConsultarArranqueDep = Annotated[ConsultarArranque, Depends(obtener_consultar_arranque)]
FijarCandadoDeAsignarDep = Annotated[
    FijarCandadoDeAsignar, Depends(obtener_fijar_candado_de_asignar)
]
ConsultarDesfaseDePartesDep = Annotated[
    ConsultarDesfaseDePartes, Depends(obtener_consultar_desfase_de_partes)
]
FijarDesfaseDePartesDep = Annotated[
    FijarDesfaseDePartes, Depends(obtener_fijar_desfase_de_partes)
]
CambiarEstadoDePartesDep = Annotated[
    CambiarEstadoDePartes, Depends(obtener_cambiar_estado_de_partes)
]
ConsultarDiferenciasDePartesDep = Annotated[
    ConsultarDiferenciasDePartes, Depends(obtener_consultar_diferencias_de_partes)
]
ConsultarAceptacionesDePartesDep = Annotated[
    ConsultarAceptacionesDePartes, Depends(obtener_consultar_aceptaciones_de_partes)
]
ConsultarBitacoraDePartesDep = Annotated[
    ConsultarBitacoraDePartes, Depends(obtener_consultar_bitacora_de_partes)
]
ConsultarPartesDep = Annotated[ConsultarPartes, Depends(obtener_consultar_partes)]
CrearObraDesdeCatalogoBaseDep = Annotated[
    CrearObraDesdeCatalogoBase, Depends(obtener_crear_obra_desde_catalogo_base)
]
CrearObraDesdeCeroDep = Annotated[CrearObraDesdeCero, Depends(obtener_crear_obra_desde_cero)]
ConsultarValuacionDep = Annotated[ConsultarValuacion, Depends(obtener_consultar_valuacion)]
RedisenarParteDep = Annotated[RedisenarParte, Depends(obtener_redisenar_parte)]
CotizarLoModificadoDep = Annotated[CotizarLoModificado, Depends(obtener_cotizar_lo_modificado)]
ConsultarCotizacionesDep = Annotated[
    ConsultarCotizaciones, Depends(obtener_consultar_cotizaciones)
]
ResponderCotizacionDep = Annotated[ResponderCotizacion, Depends(obtener_responder_cotizacion)]
ConsultarCatalogosBaseDep = Annotated[
    ConsultarCatalogosBase, Depends(obtener_consultar_catalogos_base)
]
ModificarActividadDep = Annotated[ModificarActividad, Depends(obtener_modificar_actividad)]
GestionarMatricesDeConceptoDep = Annotated[
    GestionarMatricesDeConcepto, Depends(obtener_gestionar_matrices_de_concepto)
]
FlujoDeConceptosNuevosDep = Annotated[FlujoDeConceptosNuevos, Depends(obtener_flujo_de_conceptos_nuevos_con_alta)]
AgregarActividadNuevaDep = Annotated[
    AgregarActividadNueva, Depends(obtener_agregar_actividad_nueva)
]
ConsultarModificacionesDep = Annotated[
    ConsultarModificaciones, Depends(obtener_consultar_modificaciones)
]
ConsultarCargaDePartesDep = Annotated[
    ConsultarCargaDePartes, Depends(obtener_consultar_carga_de_partes)
]
MarcarParteIndependienteDep = Annotated[
    MarcarParteIndependiente, Depends(obtener_marcar_parte_independiente)
]
FijarPlantasDeObraDep = Annotated[FijarPlantasDeObra, Depends(obtener_fijar_plantas_de_obra)]
FijarPlantasDePrototipoDep = Annotated[
    FijarPlantasDePrototipo, Depends(obtener_fijar_plantas_de_prototipo)
]

CrearProgramaBaseDep = Annotated[
    CrearProgramaBase, Depends(obtener_crear_programa_base)
]
ConsultarRutaCriticaDep = Annotated[
    ConsultarRutaCritica, Depends(obtener_consultar_ruta_critica)
]
RecalcularRutaCriticaDep = Annotated[
    RecalcularRutaCritica, Depends(obtener_recalcular_ruta_critica)
]
InstanciarProgramaObraDep = Annotated[
    InstanciarProgramaObra, Depends(obtener_instanciar_programa)
]
EditarProgramacionActividadDep = Annotated[
    EditarProgramacionActividad, Depends(obtener_editar_programacion)
]
ConfirmarAvanceDep = Annotated[ConfirmarAvance, Depends(obtener_confirmar_avance)]
ConsultarConfirmacionesDep = Annotated[
    ConsultarConfirmaciones, Depends(obtener_consultar_confirmaciones)
]
ConsultarFrentesDeObraDep = Annotated[
    ConsultarFrentesDeObra, Depends(obtener_consultar_frentes_de_obra)
]
SolicitarCierreDeFrenteDep = Annotated[
    SolicitarCierreDeFrente, Depends(obtener_solicitar_cierre_de_frente)
]
AprobarCierreDeFrenteDep = Annotated[
    AprobarCierreDeFrente, Depends(obtener_aprobar_cierre_de_frente)
]
ValidarCierreDeFrenteDep = Annotated[
    ValidarCierreDeFrente, Depends(obtener_validar_cierre_de_frente)
]
RechazarCierreDeFrenteDep = Annotated[
    RechazarCierreDeFrente, Depends(obtener_rechazar_cierre_de_frente)
]
ConsultarDesviacionesDep = Annotated[
    ConsultarDesviaciones, Depends(obtener_consultar_desviaciones)
]
CapturarCausaDeDesviacionDep = Annotated[
    CapturarCausaDeDesviacion, Depends(obtener_capturar_causa)
]
IniciarObraDep = Annotated[IniciarObra, Depends(obtener_iniciar_obra)]
ConsultarEdicionesDeProgramaDep = Annotated[
    ConsultarEdicionesDePrograma, Depends(obtener_consultar_ediciones_de_programa)
]
ConsultarReprogramacionesDep = Annotated[
    ConsultarReprogramaciones, Depends(obtener_consultar_reprogramaciones)
]
ProponerReprogramacionDep = Annotated[
    ProponerReprogramacion, Depends(obtener_proponer_reprogramacion)
]
RevisarReprogramacionDep = Annotated[
    RevisarReprogramacion, Depends(obtener_revisar_reprogramacion)
]
ValidarReprogramacionDep = Annotated[
    ValidarReprogramacion, Depends(obtener_validar_reprogramacion)
]
RechazarReprogramacionDep = Annotated[
    RechazarReprogramacion, Depends(obtener_rechazar_reprogramacion)
]
AplicarReprogramacionDep = Annotated[
    AplicarReprogramacion, Depends(obtener_aplicar_reprogramacion)
]
ObservarReprogramacionDep = Annotated[
    ObservarReprogramacion, Depends(obtener_observar_reprogramacion)
]
ReplicarProgramaEnObrasDep = Annotated[
    ReplicarProgramaEnObras, Depends(obtener_replicar_programa)
]
ConsultarArbolProgramaDep = Annotated[
    ConsultarArbolPrograma, Depends(obtener_consultar_arbol_programa)
]
ProgramarNodoDelArbolDep = Annotated[
    ProgramarNodoDelArbol, Depends(obtener_programar_nodo)
]


CrearObraDep = Annotated[CrearObra, Depends(obtener_crear_obra)]
CrearObrasEnLoteDep = Annotated[CrearObrasEnLote, Depends(obtener_crear_obras_en_lote)]
ActualizarObraDep = Annotated[ActualizarObra, Depends(obtener_actualizar_obra)]
GenerarObraDesdePrototipoDep = Annotated[
    GenerarObraDesdePrototipo, Depends(obtener_generar_obra)
]


# --- Cargas (§11.2 "Cargas", §11.3 G) ------------------------------------


def obtener_consultar_carga(sesion: SesionRLS) -> ConsultarCarga:
    return ConsultarCarga(cargas=RepositorioCargasSQL(sesion))


def obtener_revertir_carga(sesion: SesionRLS) -> RevertirCarga:
    return RevertirCarga(
        cargas=RepositorioCargasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_revertir_carga_en_cadena(sesion: SesionRLS) -> RevertirCargaEnCadena:
    return RevertirCargaEnCadena(
        cargas=RepositorioCargasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_eliminar_carga(sesion: SesionRLS) -> EliminarCarga:
    return EliminarCarga(
        cargas=RepositorioCargasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_resolver_pendiente(sesion: SesionRLS) -> ResolverPendiente:
    return ResolverPendiente(
        cargas=RepositorioCargasSQL(sesion),
        conceptos=RepositorioConceptosSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_aprobar_pendientes_en_lote(sesion: SesionRLS) -> AprobarPendientesEnLote:
    return AprobarPendientesEnLote(
        cargas=RepositorioCargasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_reiniciar_organizacion(sesion: SesionRLS) -> ReiniciarOrganizacion:
    return ReiniciarOrganizacion(
        organizacion=RepositorioOrganizacionSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


ConsultarCargaDep = Annotated[ConsultarCarga, Depends(obtener_consultar_carga)]
RevertirCargaDep = Annotated[RevertirCarga, Depends(obtener_revertir_carga)]
RevertirCargaEnCadenaDep = Annotated[
    RevertirCargaEnCadena, Depends(obtener_revertir_carga_en_cadena)
]
EliminarCargaDep = Annotated[EliminarCarga, Depends(obtener_eliminar_carga)]
ResolverPendienteDep = Annotated[ResolverPendiente, Depends(obtener_resolver_pendiente)]
AprobarPendientesEnLoteDep = Annotated[
    AprobarPendientesEnLote, Depends(obtener_aprobar_pendientes_en_lote)
]
ReiniciarOrganizacionDep = Annotated[
    ReiniciarOrganizacion, Depends(obtener_reiniciar_organizacion)
]


class FabricaDeCargas:
    """Arma el caso de uso de carga que corresponde al tipo pedido.

    El tipo llega en el **cuerpo** de la petición (`POST /cargas`), no en la
    ruta, así que no puede resolverse como una dependencia normal de FastAPI:
    el router pide la fábrica y le pasa el tipo ya validado. Sigue siendo el
    borde el que ensambla —el caso de uso no conoce `adapters.repos` ni
    `adapters.excel` (§12.11)—, solo que en dos tiempos.
    """

    _IVA_TASA = "iva_tasa"
    _IVA_DEFAULT = Decimal("0.16")
    """Default canónico del §3.5. En runtime manda Configuración (§8.7): el
    valor del código es solo el fallback."""

    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def para(self, tipo: TipoCarga) -> EjecutarCarga:
        return EjecutarCarga(
            cargas=RepositorioCargasSQL(self._sesion),
            lector=cargador_para(tipo),
            aplicador=await self._aplicador(tipo),
            uow=UnidadDeTrabajoSQL(self._sesion),
        )

    async def _aplicador(self, tipo: TipoCarga) -> AplicadorDeCarga:
        sesion = self._sesion
        cargas = RepositorioCargasSQL(sesion)

        if tipo in (TipoCarga.MATERIALES, TipoCarga.FLETES):
            return AplicadorMateriales(
                insumos=RepositorioInsumosSQL(sesion),
                unidades=RepositorioUnidadesSQL(sesion),
                familias=RepositorioFamiliasSQL(sesion),
                cargas=cargas,
            )
        if tipo is TipoCarga.MANO_DE_OBRA:
            return AplicadorCatalogoManoDeObra(
                insumos=RepositorioInsumosSQL(sesion),
                cuadrillas=RepositorioCuadrillasSQL(sesion),
                unidades=RepositorioUnidadesSQL(sesion),
                familias=RepositorioFamiliasSQL(sesion),
                detalle=RepositorioManoDeObraOpusSQL(sesion),
                cargas=cargas,
            )
        if tipo is TipoCarga.SEMILLA_CUADRILLA_RENDIMIENTO:
            return AplicadorSemillaCuadrillas(
                insumos=RepositorioInsumosSQL(sesion),
                cuadrillas=RepositorioCuadrillasSQL(sesion),
                cargas=cargas,
            )
        if tipo is TipoCarga.SUBCONTRATOS:
            return AplicadorManoObra(
                insumos=RepositorioInsumosSQL(sesion),
                unidades=RepositorioUnidadesSQL(sesion),
                familias=RepositorioFamiliasSQL(sesion),
                cuadrillas=RepositorioCuadrillasSQL(sesion),
                cargas=cargas,
                tipo=TipoInsumo.SUBCONTRATO,
            )
        if tipo is TipoCarga.TRABAJOS:
            return AplicadorTrabajos(
                insumos=RepositorioInsumosSQL(sesion),
                unidades=RepositorioUnidadesSQL(sesion),
                familias=RepositorioFamiliasSQL(sesion),
                cuadrillas=RepositorioCuadrillasSQL(sesion),
                cargas=cargas,
            )
        if tipo is TipoCarga.CUADRILLAS:
            return AplicadorCuadrillas(
                cuadrillas=RepositorioCuadrillasSQL(sesion),
                insumos=RepositorioInsumosSQL(sesion),
                unidades=RepositorioUnidadesSQL(sesion),
                cargas=cargas,
            )
        if tipo is TipoCarga.CATALOGO_CONCEPTOS:
            return AplicadorConceptosBase(
                conceptos=RepositorioConceptosSQL(sesion),
                unidades=RepositorioUnidadesSQL(sesion),
                cargas=cargas,
                # El oficio con el que se ejecuta el concepto (0047). Se pasa
                # solo aquí: un concepto auxiliar no se contrata por oficio.
                especialidades=RepositorioEspecialidadesSQL(sesion),
            )
        if tipo is TipoCarga.CONCEPTOS_AUXILIARES:
            return AplicadorConceptosBase(
                conceptos=RepositorioConceptosSQL(sesion),
                unidades=RepositorioUnidadesSQL(sesion),
                cargas=cargas,
                tipo=TipoConcepto.AUXILIAR,
                prefijo_clave="AUX",
            )
        if tipo is TipoCarga.NIVELES:
            return AplicadorNiveles(niveles_etapas=RepositorioNivelesEtapasSQL(sesion))
        if tipo is TipoCarga.ETAPAS_CONSTRUCTIVAS:
            return AplicadorEtapasConstructivas(
                niveles_etapas=RepositorioNivelesEtapasSQL(sesion),
                # El frente de cada etapa (0045). El catálogo se lee para
                # resolverlo por nombre y para crear el que no exista: el
                # archivo del cliente es la autoridad sobre su vocabulario.
                frentes=RepositorioFrentesSQL(sesion),
                cargas=cargas,
            )
        if tipo is TipoCarga.UNIDADES:
            return AplicadorUnidades(unidades=RepositorioUnidadesSQL(sesion), cargas=cargas)
        if tipo is TipoCarga.FAMILIAS:
            return AplicadorFamilias(familias=RepositorioFamiliasSQL(sesion), cargas=cargas)
        if tipo is TipoCarga.CONTRATISTAS:
            return AplicadorContratistas(
                contratistas=RepositorioContratistasSQL(sesion),
                # Los frentes se leen para resolver las claves del archivo a
                # ids: el cargador habla en claves porque es lo que una persona
                # escribe en un Excel.
                frentes=RepositorioFrentesSQL(sesion),
                cargas=cargas,
                # El otro eje: qué oficios sabe hacer (0047).
                especialidades=RepositorioEspecialidadesSQL(sesion),
            )
        if tipo is TipoCarga.CPU:
            return AplicadorCPU(
                conceptos=RepositorioConceptosSQL(sesion),
                insumos=RepositorioInsumosSQL(sesion),
                unidades=RepositorioUnidadesSQL(sesion),
                familias=RepositorioFamiliasSQL(sesion),
                cargas=cargas,
                cuadrillas=RepositorioCuadrillasSQL(sesion),
            )
        if tipo is TipoCarga.ALMACEN:
            tasa = await RepositorioConfiguracionSQL(sesion).decimal(
                self._IVA_TASA, self._IVA_DEFAULT
            )
            return AplicadorAlmacen(
                materiales=RepositorioMaterialesSQL(sesion),
                insumos=RepositorioInsumosSQL(sesion),
                obras=RepositorioObrasSQL(sesion),
                contratistas=RepositorioContratistasSQL(sesion),
                conceptos=RepositorioConceptosSQL(sesion),
                familias=RepositorioFamiliasSQL(sesion),
                cargas=cargas,
                tasa_iva=tasa,
            )
        if tipo in (TipoCarga.PROTOTIPOS, TipoCarga.PRESUPUESTO):
            # Un solo tipo de carga en la pantalla, dos formatos de archivo:
            # el alta plana y la ingeniería por prototipo. `CargadorPrototipos`
            # ya distinguió cuál llegó; `AplicadorDePrototipos` lo despacha.
            # `PRESUPUESTO` sigue aceptándose por si alguien lo pide por API,
            # pero el árbol y el plano funcionan igual en cualquiera de los dos.
            return AplicadorDePrototipos(
                plano=AplicadorPrototipos(
                    prototipos=RepositorioPrototiposSQL(sesion),
                    proyectos=RepositorioProyectosSQL(sesion),
                ),
                ingenieria=AplicadorPresupuesto(
                    conceptos=RepositorioConceptosSQL(sesion),
                    insumos=RepositorioInsumosSQL(sesion),
                    unidades=RepositorioUnidadesSQL(sesion),
                    prototipos=RepositorioPrototiposSQL(sesion),
                    prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
                    niveles_etapas=RepositorioNivelesEtapasSQL(sesion),
                    presupuestos=RepositorioPresupuestosSQL(sesion),
                    cargas=cargas,
                ),
            )
        if tipo is TipoCarga.PROGRAMA_BASE:
            return AplicadorProgramaBase(
                prototipos=RepositorioPrototiposSQL(sesion),
                prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
                crear_programa_base=CrearProgramaBase(
                    programas=RepositorioProgramasSQL(sesion),
                    uow=UnidadDeTrabajoSQL(sesion),
                ),
            )
        if tipo is TipoCarga.INGENIERIA_LOTE:
            return AplicadorIngenieriaLote(
                obras=RepositorioObrasSQL(sesion),
                prototipos=RepositorioPrototiposSQL(sesion),
                prototipo_nodos=RepositorioPrototipoNodoSQL(sesion),
                conceptos=RepositorioConceptosSQL(sesion),
                desviaciones=RepositorioDesviacionesSQL(sesion),
                ingenieria_insumos=RepositorioIngenieriaLoteInsumosSQL(sesion),
                cargas=cargas,
                arbol=obtener_arbol_de_obra(sesion),
            )
        # `cargador_para` ya rechazó los tipos sin cargador; llegar aquí
        # significa que se agregó uno y se olvidó su aplicador.
        raise TipoDeCargaSinCargador(
            f"El tipo {tipo!r} tiene cargador pero no aplicador (§10.6)."
        )


def obtener_fabrica_de_cargas(sesion: SesionRLS) -> FabricaDeCargas:
    return FabricaDeCargas(sesion)


FabricaDeCargasDep = Annotated[FabricaDeCargas, Depends(obtener_fabrica_de_cargas)]


# --- Identidad y equipo (§5.1) -------------------------------------------
#
# El proveedor de auth se construye aquí, igual que un repositorio: para el
# caso de uso es un puerto más. Se instancia por petición y no una vez al
# arranque porque no guarda estado —abre su cliente HTTP en cada llamada— y así
# un cambio de variables de entorno no exige redesplegar para tomar efecto.


def obtener_crear_usuario(sesion: SesionRLS) -> CrearUsuario:
    return CrearUsuario(
        usuarios=RepositorioUsuariosSQL(sesion),
        auth=AdminDeSupabase(),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_actualizar_usuario(sesion: SesionRLS) -> ActualizarUsuario:
    return ActualizarUsuario(
        usuarios=RepositorioUsuariosSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_resetear_contrasena(sesion: SesionRLS) -> ResetearContrasena:
    return ResetearContrasena(
        usuarios=RepositorioUsuariosSQL(sesion),
        auth=AdminDeSupabase(),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_asignar_alcance(sesion: SesionRLS) -> AsignarAlcance:
    return AsignarAlcance(
        usuarios=RepositorioUsuariosSQL(sesion),
        asignaciones=RepositorioAsignacionesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


CrearUsuarioDep = Annotated[CrearUsuario, Depends(obtener_crear_usuario)]
ActualizarUsuarioDep = Annotated[
    ActualizarUsuario, Depends(obtener_actualizar_usuario)
]
ResetearContrasenaDep = Annotated[
    ResetearContrasena, Depends(obtener_resetear_contrasena)
]
AsignarAlcanceDep = Annotated[AsignarAlcance, Depends(obtener_asignar_alcance)]


def obtener_dar_de_alta_extra(sesion: SesionRLS) -> DarDeAltaExtra:
    return DarDeAltaExtra(
        actividades=RepositorioActividadesSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


DarDeAltaExtraDep = Annotated[DarDeAltaExtra, Depends(obtener_dar_de_alta_extra)]


# --- Cierre de obra final (§11.3 D) --------------------------------------


def obtener_abrir_cierre_de_obra(sesion: SesionRLS) -> AbrirCierreDeObra:
    return AbrirCierreDeObra(
        cierres=RepositorioCierresDeObraSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
    )


def obtener_participar_en_cierre(sesion: SesionRLS, ctx: ContextoActual) -> Participar:
    return Participar(
        cierres=RepositorioCierresDeObraSQL(sesion),
        obras=RepositorioObrasSQL(sesion),
        uow=UnidadDeTrabajoSQL(sesion),
        # Ya no está vacío: desde la Fase 16, `CierreDeObraCompletado` se
        # anuncia en vivo (§11.2). Sigue sin tener manejadores de negocio —lo
        # que el cierre debía congelar lo escribe `Participar` dentro de su
        # unidad de trabajo—, y ese sigue siendo el motivo de que el bus se
        # inyecte siempre: suscribir el primero es agregar una línea aquí.
        eventos=suscribir_avisos(BusEnProceso(), ctx=ctx, canal=canal_de_avisos),
    )


def obtener_consultar_cierre_de_obra(sesion: SesionRLS) -> ConsultarCierreDeObra:
    return ConsultarCierreDeObra(cierres=RepositorioCierresDeObraSQL(sesion))


AbrirCierreDeObraDep = Annotated[
    AbrirCierreDeObra, Depends(obtener_abrir_cierre_de_obra)
]
ParticiparEnCierreDep = Annotated[Participar, Depends(obtener_participar_en_cierre)]
ConsultarCierreDeObraDep = Annotated[
    ConsultarCierreDeObra, Depends(obtener_consultar_cierre_de_obra)
]
