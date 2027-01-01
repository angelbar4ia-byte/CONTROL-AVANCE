"""Router raíz de la API v1.

Spec §11.2 (endpoints por contexto).

Cada módulo del §11.1 aporta su router. Al agregar uno nuevo se registra aquí
y su contrato entra solo a `openapi.json`, de donde Orval genera los hooks de
TanStack Query para web y móvil (§12.2).
"""

from __future__ import annotations

from fastapi import APIRouter

from obractrl.adapters.api.v1.alineacion_de_hojas import (
    router as router_alineacion_de_hojas,
)
from obractrl.adapters.api.v1.arbol import router as router_arbol
from obractrl.adapters.api.v1.arbol_de_obra import router as router_arbol_de_obra
from obractrl.adapters.api.v1.artefactos import router as router_artefactos
from obractrl.adapters.api.v1.autorizacion_de_elementos import (
    router as router_autorizacion_de_elementos,
)
from obractrl.adapters.api.v1.avance import router as router_avance
from obractrl.adapters.api.v1.bastones import router as router_bastones
from obractrl.adapters.api.v1.biblioteca_de_elementos import (
    router as router_biblioteca_de_elementos,
)
from obractrl.adapters.api.v1.bitacora import router as router_bitacora
from obractrl.adapters.api.v1.cambios_de_unidad import router as router_cambios_de_unidad
from obractrl.adapters.api.v1.capas_de_muro import router as router_capas_de_muro
from obractrl.adapters.api.v1.cargas import router as router_cargas
from obractrl.adapters.api.v1.carpinteria import router as router_carpinteria
from obractrl.adapters.api.v1.castillos_de_la_red import (
    router as router_castillos_de_la_red,
)
from obractrl.adapters.api.v1.catalogo_global import router as router_catalogo_global
from obractrl.adapters.api.v1.catalogo_guia import router as router_catalogo_guia
from obractrl.adapters.api.v1.catalogos import router as router_catalogos
from obractrl.adapters.api.v1.catalogos_de_artefacto import (
    router as router_catalogos_de_artefacto,
)
from obractrl.adapters.api.v1.cierres import router as router_cierres
from obractrl.adapters.api.v1.cierres_frente import router as router_cierres_frente
from obractrl.adapters.api.v1.cierres_obra import router as router_cierres_obra
from obractrl.adapters.api.v1.cimentacion_de_red import (
    router as router_cimentacion_de_red,
)
from obractrl.adapters.api.v1.cimientos import router as router_cimientos
from obractrl.adapters.api.v1.circuitos_electricos import (
    router as router_circuitos_electricos,
)
from obractrl.adapters.api.v1.cliente import router as router_cliente
from obractrl.adapters.api.v1.comprobaciones import router as router_comprobaciones
from obractrl.adapters.api.v1.conceptos_de_elemento import (
    router as router_conceptos_de_elemento,
)
from obractrl.adapters.api.v1.confirmacion_avance import (
    router as router_confirmacion_avance,
)
from obractrl.adapters.api.v1.control_cambio import (
    router as router_control_cambio,
)
from obractrl.adapters.api.v1.correcciones_de_catalogo import (
    router as router_correcciones_de_catalogo,
)
from obractrl.adapters.api.v1.cotizaciones_de_hoja import (
    router as router_cotizaciones_de_hoja,
)
from obractrl.adapters.api.v1.cuantificacion import router as router_cuantificacion
from obractrl.adapters.api.v1.desviaciones import router as router_desviaciones
from obractrl.adapters.api.v1.diseno_de_prototipo import (
    router as router_diseno_de_prototipo,
)
from obractrl.adapters.api.v1.dispositivos import router as router_dispositivos
from obractrl.adapters.api.v1.elementos_de_estructura import (
    router as router_elementos_de_estructura,
)
from obractrl.adapters.api.v1.elementos_estructurales import (
    router as router_elementos_estructurales,
)
from obractrl.adapters.api.v1.elementos_parametricos import (
    router as router_elementos_parametricos,
)
from obractrl.adapters.api.v1.enlaces_de_hoja import router as router_enlaces_de_hoja
from obractrl.adapters.api.v1.ensambles import router as router_ensambles
from obractrl.adapters.api.v1.entrega_erp import router as router_entrega_erp
from obractrl.adapters.api.v1.escaleras import router as router_escaleras
from obractrl.adapters.api.v1.espacios import router as router_espacios
from obractrl.adapters.api.v1.espacios_prototipo import (
    router as router_espacios_prototipo,
)
from obractrl.adapters.api.v1.estimacion import router as router_estimacion
from obractrl.adapters.api.v1.evaluaciones import router as router_evaluaciones
from obractrl.adapters.api.v1.eventos import router as router_eventos
from obractrl.adapters.api.v1.evidencias import router as router_evidencias
from obractrl.adapters.api.v1.expediente import router as router_expediente
from obractrl.adapters.api.v1.fachada_por_bandas import (
    router as router_fachada_por_bandas,
)
from obractrl.adapters.api.v1.hojas_de_presupuesto import (
    router as router_hojas_de_presupuesto,
)
from obractrl.adapters.api.v1.identidad import router as router_identidad
from obractrl.adapters.api.v1.incidencias import router as router_incidencias
from obractrl.adapters.api.v1.indirectos_de_hoja import (
    router as router_indirectos_de_hoja,
)
from obractrl.adapters.api.v1.ingenieria_de_solicitud import (
    router as router_ingenieria_de_solicitud,
)
from obractrl.adapters.api.v1.instalaciones_autotrazadas import (
    router as router_instalaciones_autotrazadas,
)
from obractrl.adapters.api.v1.instalaciones_de_gas import (
    router as router_instalaciones_de_gas,
)
from obractrl.adapters.api.v1.instalaciones_electricas import (
    router as router_instalaciones_electricas,
)
from obractrl.adapters.api.v1.instalaciones_hidrosanitarias import (
    router as router_instalaciones_hidrosanitarias,
)
from obractrl.adapters.api.v1.insumos import router as router_insumos
from obractrl.adapters.api.v1.insumos_de_elemento import (
    router as router_insumos_de_elemento,
)
from obractrl.adapters.api.v1.laminas import router as router_laminas
from obractrl.adapters.api.v1.losas import router as router_losas
from obractrl.adapters.api.v1.materiales import router as router_materiales
from obractrl.adapters.api.v1.mediciones import router as router_mediciones
from obractrl.adapters.api.v1.muros_de_concreto import router as router_muros_de_concreto
from obractrl.adapters.api.v1.muros_de_sillar import router as router_muros_de_sillar
from obractrl.adapters.api.v1.muros_de_tabique import router as router_muros_de_tabique
from obractrl.adapters.api.v1.niveles_de_obra import router as router_niveles_de_obra
from obractrl.adapters.api.v1.niveles_de_piso_a_techo import (
    router as router_niveles_de_piso_a_techo,
)
from obractrl.adapters.api.v1.obras import router as router_obras
from obractrl.adapters.api.v1.organizacion import router as router_organizacion
from obractrl.adapters.api.v1.parametrico import router as router_parametrico
from obractrl.adapters.api.v1.partes import router as router_partes
from obractrl.adapters.api.v1.planeacion import router as router_planeacion
from obractrl.adapters.api.v1.plantillas_de_muro import (
    router as router_plantillas_de_muro,
)
from obractrl.adapters.api.v1.precio_m2_de_la_obra import (
    router as router_precio_m2_de_la_obra,
)
from obractrl.adapters.api.v1.presupuesto import router as router_presupuesto
from obractrl.adapters.api.v1.procesos import router as router_procesos
from obractrl.adapters.api.v1.programa_de_hoja import (
    router as router_programa_de_hoja,
)
from obractrl.adapters.api.v1.programacion import router as router_programacion
from obractrl.adapters.api.v1.propuestas import router as router_propuestas
from obractrl.adapters.api.v1.proyectos import router as router_proyectos
from obractrl.adapters.api.v1.rastro_de_artefactos import (
    router as router_rastro_de_artefactos,
)
from obractrl.adapters.api.v1.receta_acero import router as router_receta_acero
from obractrl.adapters.api.v1.recintos import router as router_recintos
from obractrl.adapters.api.v1.red_de_muros import router as router_red_de_muros
from obractrl.adapters.api.v1.rellenos import router as router_rellenos
from obractrl.adapters.api.v1.reportes import router as router_reportes
from obractrl.adapters.api.v1.reprogramaciones import router as router_reprogramaciones
from obractrl.adapters.api.v1.revisiones import router as router_revisiones
from obractrl.adapters.api.v1.salidas_en_otra_partida import (
    router as router_salidas_en_otra_partida,
)
from obractrl.adapters.api.v1.semilla_de_confinado import (
    router as router_semilla_de_confinado,
)
from obractrl.adapters.api.v1.solicitud_en_plano import (
    router as router_solicitud_en_plano,
)
from obractrl.adapters.api.v1.solicitudes_cambio import (
    router as router_solicitudes_cambio,
)
from obractrl.adapters.api.v1.tipos_de_espacio import router as router_tipos_de_espacio
from obractrl.adapters.api.v1.torre import router as router_torre
from obractrl.adapters.api.v1.usuarios import router as router_usuarios
from obractrl.adapters.api.v1.vanos_catalogo import router as router_vanos_catalogo
from obractrl.adapters.api.v1.versiones_de_prototipo import (
    router as router_versiones_de_prototipo,
)
from obractrl.adapters.api.v1.zapatas_corridas import router as router_zapatas_corridas
from obractrl.adapters.api.v1.zonas_de_losa import router as router_zonas_de_losa

api_v1 = APIRouter()

api_v1.include_router(router_cliente)
api_v1.include_router(router_identidad)
api_v1.include_router(router_dispositivos)
api_v1.include_router(router_usuarios)
api_v1.include_router(router_torre)
api_v1.include_router(router_proyectos)
api_v1.include_router(router_catalogos)
api_v1.include_router(router_catalogo_global)
api_v1.include_router(router_hojas_de_presupuesto)
api_v1.include_router(router_cotizaciones_de_hoja)
api_v1.include_router(router_programa_de_hoja)
api_v1.include_router(router_indirectos_de_hoja)
api_v1.include_router(router_rastro_de_artefactos)
api_v1.include_router(router_laminas)
api_v1.include_router(router_ensambles)
api_v1.include_router(router_obras)
api_v1.include_router(router_organizacion)
api_v1.include_router(router_programacion)
api_v1.include_router(router_presupuesto)
api_v1.include_router(router_avance)
api_v1.include_router(router_comprobaciones)
api_v1.include_router(router_confirmacion_avance)
api_v1.include_router(router_cierres)
api_v1.include_router(router_cierres_frente)
api_v1.include_router(router_cierres_obra)
api_v1.include_router(router_estimacion)
api_v1.include_router(router_materiales)
api_v1.include_router(router_incidencias)
api_v1.include_router(router_insumos)
api_v1.include_router(router_planeacion)
api_v1.include_router(router_control_cambio)
api_v1.include_router(router_solicitudes_cambio)
api_v1.include_router(router_precio_m2_de_la_obra)
api_v1.include_router(router_ingenieria_de_solicitud)
api_v1.include_router(router_solicitud_en_plano)
api_v1.include_router(router_entrega_erp)
api_v1.include_router(router_evaluaciones)
api_v1.include_router(router_revisiones)
api_v1.include_router(router_evidencias)
api_v1.include_router(router_cargas)
api_v1.include_router(router_expediente)
api_v1.include_router(router_cuantificacion)
api_v1.include_router(router_mediciones)
api_v1.include_router(router_elementos_parametricos)
api_v1.include_router(router_semilla_de_confinado)
api_v1.include_router(router_conceptos_de_elemento)
api_v1.include_router(router_autorizacion_de_elementos)
api_v1.include_router(router_insumos_de_elemento)
# Antes que la biblioteca: `/biblioteca-de-elementos/{clave}/calcular` también casaría con `receta-acero`.
api_v1.include_router(router_receta_acero)
api_v1.include_router(router_elementos_de_estructura)
api_v1.include_router(router_elementos_estructurales)
api_v1.include_router(router_muros_de_tabique)
api_v1.include_router(router_muros_de_sillar)
api_v1.include_router(router_losas)
api_v1.include_router(router_rellenos)
api_v1.include_router(router_escaleras)
api_v1.include_router(router_cimientos)
api_v1.include_router(router_muros_de_concreto)
api_v1.include_router(router_zapatas_corridas)
api_v1.include_router(router_instalaciones_hidrosanitarias)
api_v1.include_router(router_instalaciones_de_gas)
api_v1.include_router(router_instalaciones_autotrazadas)
api_v1.include_router(router_salidas_en_otra_partida)
api_v1.include_router(router_alineacion_de_hojas)
api_v1.include_router(router_instalaciones_electricas)
api_v1.include_router(router_circuitos_electricos)
api_v1.include_router(router_bastones)
api_v1.include_router(router_plantillas_de_muro)
api_v1.include_router(router_artefactos)
api_v1.include_router(router_capas_de_muro)
api_v1.include_router(router_catalogo_guia)
api_v1.include_router(router_catalogos_de_artefacto)
api_v1.include_router(router_zonas_de_losa)
api_v1.include_router(router_espacios)
api_v1.include_router(router_tipos_de_espacio)
api_v1.include_router(router_niveles_de_obra)
api_v1.include_router(router_niveles_de_piso_a_techo)
api_v1.include_router(router_red_de_muros)
api_v1.include_router(router_cimentacion_de_red)
api_v1.include_router(router_castillos_de_la_red)
api_v1.include_router(router_recintos)
api_v1.include_router(router_espacios_prototipo)
api_v1.include_router(router_versiones_de_prototipo)
api_v1.include_router(router_diseno_de_prototipo)
api_v1.include_router(router_fachada_por_bandas)
api_v1.include_router(router_correcciones_de_catalogo)
api_v1.include_router(router_parametrico)
api_v1.include_router(router_biblioteca_de_elementos)
api_v1.include_router(router_vanos_catalogo)
api_v1.include_router(router_carpinteria)
api_v1.include_router(router_cambios_de_unidad)
api_v1.include_router(router_arbol_de_obra)
api_v1.include_router(router_enlaces_de_hoja)
api_v1.include_router(router_propuestas)
api_v1.include_router(router_arbol)
api_v1.include_router(router_desviaciones)
api_v1.include_router(router_reportes)
api_v1.include_router(router_procesos)
api_v1.include_router(router_bitacora)
api_v1.include_router(router_eventos)

# El §11.2 queda cubierto: `POST /reportes/{tipo}` genérico, procesos (§7.9)
# y tiempo real entraron en la Fase 16. El tiempo real vive en `eventos.py` y
# es SSE (`GET /events`), la alternativa que el propio §11.2 nombra.
__all__ = ["api_v1"]
api_v1.include_router(router_reprogramaciones)
api_v1.include_router(router_partes)
