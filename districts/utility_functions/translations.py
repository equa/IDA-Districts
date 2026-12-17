import configparser
import json
import os

from qgis.PyQt.QtCore import QCoreApplication, QSettings, QTranslator

SUPPORT_EMAIL = 'districts.support@equa.se'


def languageCode(locale):
    """two-letter language of a QGIS locale ('sv_SE' -> 'sv'); a missing or empty locale counts as English"""
    return (locale or '')[:2].lower() or 'en'


def languageFiles(plugin_dir, locale):
    """.qm files to install, in order: English first, so Qt falls back to it for a text the language lacks
    (and the key-based texts of @default never show as keys)"""
    files = [os.path.join(plugin_dir, 'i18n', 'districts_en.qm')]
    code = languageCode(locale)
    path = os.path.join(plugin_dir, 'i18n', f'districts_{code}.qm')
    if code != 'en' and os.path.exists(path):
        files.append(path)
    return [f for f in files if os.path.exists(f)]


def installTranslators(plugin_dir, locale):
    translators = []
    for path in languageFiles(plugin_dir, locale):
        translator = QTranslator()
        if translator.load(path):
            QCoreApplication.installTranslator(translator)
            translators.append(translator)
    return translators


def removeTranslators(translators):
    for translator in translators:
        QCoreApplication.removeTranslator(translator)


def loadLanguages(plugin_dir):
    """{code: {'status': 'source'|'reviewed'|'draft', 'name': ..., 'reviewer': ..., 'date': ...}} of i18n/languages.json"""
    with open(os.path.join(plugin_dir, 'i18n', 'languages.json'), encoding='utf-8') as f:
        return json.load(f)


def languageStatus(plugin_dir, code):
    return loadLanguages(plugin_dir).get(code, {}).get('status')


def trackerUrl(plugin_dir):
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(os.path.join(plugin_dir, 'metadata.txt'), encoding='utf-8')
    return parser.get('general', 'tracker', fallback='')


def showDraftNotice(message_bar, plugin_dir, locale, level, settings=None):
    """Once per profile and language: the active language is a draft translation. Returns True if shown."""
    code = languageCode(locale)
    languages = loadLanguages(plugin_dir)
    if languages.get(code, {}).get('status') != 'draft':
        return False
    settings = settings if settings is not None else QSettings()
    key = f'districts/draft_notice_{code}'
    if settings.value(key, False, type=bool):
        return False
    text = tr_msg('The {} translation of the Districts Modeler is a draft. Please report wrong or unclear texts '
                  'to {} or on the wiki page <a href="{}">Known bugs</a>.').format(
        languages[code].get('name', code), SUPPORT_EMAIL, trackerUrl(plugin_dir))
    message_bar.pushMessage('Districts Modeler', text, level=level, duration=0)
    settings.setValue(key, True)
    return True


def tr(context,key):
    return QCoreApplication.translate(context, key)

def tr_msg(text):
    """Translation of a message for the user (state message, info, warning, error): the english text is the source
    (context 'Messages' of i18n/districts_*.ts), so a text without translation is shown in english.
    Placeholders are filled after the translation: tr_msg("Version {} does already exist!").format(name)"""
    return QCoreApplication.translate('Messages', text)

def betaTitle(text):
    """title of a window of a beta feature"""
    return tr_msg('{} (Beta)').format(text)

def staticsBetaNote():
    return tr_msg('Beta feature: the pipe statics is still being validated. Check its results independently before you use them for a design.')

def _register_translation_keys():
    #general
    tr("description")
    tr("invoked_features")
    tr("prn_results")
    tr("db_results")
    tr("select_directory")
    tr("select_file")
    tr("variables")
    tr("alias")
    tr("sequence")
    tr("no_pipe")
    tr("no_pipe_bundles_found")
    tr("compare_with_parent_version")
    tr("no_parent_version")
    tr("no_pipe_in_parent_version")
    tr("name")
    tr("networks")
    tr("templates")
    tr("ids")
    tr("simulation_results")
    tr("check_special_characters")
    tr("selection")
    tr("true")
    tr("True")
    tr("false")
    tr("False")
    
    #project
    tr("project")
    tr("version")
    
    #apply functions
    tr("min")
    tr("max")
    tr("average")
    tr("add")
    tr("same_signal")
    tr("individual_signals")
    
    #feature types
    tr("customer")
    tr("line")
    tr("energy_plant")
    tr("customers")
    tr("lines")
    tr("junctions")
    tr("energy_plants")
    tr("supervisory")
    tr("buildings")
    tr("streets")
    
    #pipe ambient
    tr("ambient_air")
    tr("ground")
    tr("duct")

    #sensor target
    tr("custom")
    tr("hcmode")

    #measure
    tr("temperature")
    tr("pressure")
    tr("mass_flow")
    tr("power")
    tr("custom")

    #prefered_conn_dir
    tr("supply")
    tr("return")
    tr("Zone_sup_hot")
    tr("Zone_rtn_hot")
    tr("Zone_sup_cold")
    tr("Zone_ret_cold")
    tr("AHU_sup_hot")
    tr("AHU_rtn_hot")
    tr("AHU_sup_cold")
    tr("AHU_rtn_cold")
    
    #dropdown 
    tr("check_all_items")
    
    #kpi
    tr("tsup_mean_ep")
    tr("tsup_max_ep")
    tr("tsup_min_ep")
    tr("tret_mean_ep")
    tr("tret_max_ep")
    tr("tret_min_ep")
    tr("qsup_heat_ep")
    tr("qsup_cold_ep")
    tr("qsup_ep")
    
    tr("tsup_mean_c")
    tr("tsup_max_c")
    tr("tsup_min_c")
    tr("tret_mean_c")
    tr("tret_max_c")
    tr("tret_min_c")
    tr("qsup_heat_c")
    tr("qsup_cold_c")
    tr("qsup_c")
    
    tr("qamb")
    tr("qcoll")
    tr("volume")
    
    tr("qsup_heat_spec_c")
    tr("qsup_cold_spec_c")
    tr("qsup_spec_c")

    tr("qsup_heat_density_c")
    tr("qsup_cold_density_c")
    tr("qsup_density_c")

    tr("qsup_heat_linedensity_c")
    tr("qsup_cold_linedensity_c")
    tr("qsup_linedensity_c")
    
    tr("eff_width")
    
    #parmruns
    tr("parametric_runs")
    tr("used")
    tr("parmrun_results")
    tr("customer_model_calibration")
    tr("new_parametric_run")
    tr("info_calibration")
    tr("tooltip_openParmrunTemplate")
    tr("tooltip_startCallibration")
    tr("tooltip_openParmrunResult")
    tr("tooltip_saveParmrunResult")
    
    #tables
    tr("unit")
    tr("value")
    tr("kpi")
    tr("length")
    tr("innerdiameter")
    tr("pipe")
    tr("costs")
    
    #headers
    tr("pipe_info_titel")
    tr("network")
    tr("map_plots")
    
    #fields 
    tr("id")
    tr("template")
    tr("template_name")
    tr("network")
    tr("submodel")
    tr("load_w")
    tr("heating_load_w")
    tr("cooling_load_w")
    tr("gfa_m2")
    tr("type")
    tr("pipe_bundle_type_id")
    tr("zeta")
    tr("n_connections")
    tr("length_m")
    tr("costs_eur7m")
    tr("surface")
    tr("n_loops")
    tr("t_mean_init")
    tr("b_id")
    tr("z_id")
    tr("substation_id")
    tr("z_bh_m")
    tr("z_height_m")
    
    #groups
    tr("general")
    tr("physical_data")
    tr("simulation_data")
    tr("meta_data")
    
    #layer categories
    tr("unkown")
    #junctions
    tr("cross")
    tr("end_cap")
    tr("reducer")
    tr("tee")
    tr("y_connector")
    #lines
    tr("service_pipe")
    tr("distribution_pipe")
    tr("transmission_pipe")
    tr("station_pipe")
    tr("customer_pipe")
    #customers
    tr("simplified_consumer")
    tr("simplified_consumer_2sup_2ret")
    tr("simplified_consumer_2sup_1ret")
    tr("simplified_consumer_hp")
    #energy_plants
    tr("ideal_heat_source")
    tr("ideal_cooling_source")
    tr("ideal_heat_cooling_source_2sup_2ret")
    tr("ideal_heat_cooling_source_2sup_1ret")
    
    #buttons
    tr("set_load_attribute")
    tr("set_gfa_attribute")
    tr("style_pipe_diameter")
    tr("height_check")

    #height check
    tr("height")
    tr("points")
    tr("z_missing")
    tr("dz_node_line")
    tr("dz_line_line")
    tr("vertical_jump")
    tr("too_steep")
    tr("no_heights_found")
    tr("no_height_issues")
    tr("height_check_failed")

    #zeta values
    tr("calculate_junction_zeta")
    tr("calculate_junction_zeta_tooltip")
    tr("zeta_reference_info")
    tr("zeta_tee")
    tr("zeta_cross")
    tr("zeta_run")
    tr("zeta_branch")
    tr("zeta_default_values")
    tr("zeta_values_tooltip")
    tr("pipe_laying_info")
    tr("network_topology_info")
    tr("pipe_sizing_info")
    tr("dynamic_pipe_sizing_info")
    tr("cost_optimization_info")
    tr("version_npv_info")
    tr("economic_scenarios_info")
    tr("show_on_map_info")
    tr("load_results_info")
    tr("network_report_info")
    tr("zeta_values")
    tr("zeta_values_info")
    tr("zeta_values_failed")
    tr("zeta_labels")
    tr("with_zeta")
    tr("junction_connections")
    tr("zeta_pipe_friction")
    tr("zeta_pipe_friction_tooltip")
    tr("flow_velocity")
    tr("zeta_kinematic_viscosity")
    tr("zeta_color_by_share")
    tr("zeta_local_share_median")
    tr("layers")
    tr("style")
    tr("color_ramp")
    tr("invert_color_ramp")
    tr("classes")
    tr("customer_data_sheet")
    tr("disconnect")
    tr("import")
    tr("cancel")
    tr("create")
    tr("ok")
    tr("add_btn")
    tr("delete")
    tr("save")
    tr("reject")
    tr("start")
    tr("pause_resume")
    tr("stop")
    tr("connect")
    
    #templates
    tr("empty_project")
    tr("heating_network")
    tr("db_default_values")
    tr("low_temperature_network")
    tr("secondary_network")
    tr("hc_network")
    tr("dynamic_optimization")
    tr("network_extension")
    
    #descriptions
    tr("description_importPRNData")
    tr("description_importLineFeature")
    tr("description_importFeaturePoint")
    
    #pipe sizing dialog
    tr("pipe_sizing")
    tr("select_considered_pipes")
    tr("supply_temperature")
    tr("return_temperature")
    tr("load_column")
    tr("consider_the_simultaneity_of_energy_consumption")
    tr("lines_energy_demand")
    tr("sizing_according_to_customers_energy_demand_and_shortest_path_from_customer_to_main_energy_plant")
    tr("main_energy_plant")
    tr("kinematic_viscosity")
    tr("ambient_mapping")
    tr("dp_specific")
    tr("liquid_circuits")
    tr("select_considerable_pipes_per_sequence")

    #plot dialogs
    tr("sync_temporal_controler")
    tr("heat_balance")
    tr("mass_balance")
    tr("Qamb")
    tr("time")
    tr("energy")
    tr("specific_dp")
    
    #pipe laying algroithm dialog
    tr("pipe_laying_algorithm")
    tr("generate_heating_network")
    tr("lines_template")
    tr("type_settings_for_heating_and_cooling")
    tr("extend_existing_network")
    tr("amortization_period")
    tr("cold_costs")
    tr("Cold_loss")
    tr("consider_trench_and_pipe_costs")
    tr("line_type")
    tr("minimum_cooling_load")
    tr("minimum_cold_demand")
    tr("minimum_linear_cold_density")
    tr("minimum_supply_temperature")
    tr("constraints")
    tr("generate_cooling_network")
    tr("heat_costs")
    tr("heat_loss")
    tr("minimum_heating_load")
    tr("minimum_heat_demand")
    tr("minimum_linear_heat_density")
    tr("maximum_supply_temperature")
    tr("keep_unconnected_customers")

    #path_report
    tr("simulation_time")
    tr("dt_substation")
    tr("pressure_loss")
    
    #topology dialog
    tr("snapping_tolerance")
    tr("redraw_submodel_polygon")
    tr("delete_unconnected_customers")
    tr("delete_unconnected_lines")
    tr("connect_unconnected_plants_to_network")
    tr("connect_unconnected_customers_to_network")
    tr("customer_template")
    tr("add_customers_to_unconnected_network_ends")
    tr("delete_unconnected_network_ends")
    tr("override_templates")
    tr("keep_templates")
    tr("generate_topology")

    #add child version dialogs
    tr("add_child_version")
    tr("child_version_name")

    #rename version dialogs
    tr("rename_version")
    tr("new_version_name")

    #pipe bundle editor dialogs
    tr("generate_pipe_bundles")
    tr("pipe_constructions")
    tr("horizontal_distance")
    tr("depth")
    tr("no_parallel_pipes")
    tr("no_layers")
    tr("description_pipe_bundle_editor")
    tr("fields_of_layer")
    tr("add_pipe_bundle_field_to_layer")
    tr("pipe_bundle_editor")
    tr("extend_pipe_bundles")
    tr("truncate_existing_pipe_bundles_and_their_constructions")
    tr("ambient_mapping")
    tr("pipe_bundle_attributes")

    #save as version dialogs
    tr("save_project_version_as")
    tr("project_version_name")

    #network dialog
    tr("t_ref")
    
    #liquids
    tr("Water")
    tr("Freezium")
    tr("Ethylene_Glycol")
    tr("Propylene_Glycol")
    tr("Ethanol")
    tr("Methanol")
    tr("Glycerol")
    tr("Ammonia")
    tr("Potassium_Carbonate")
    tr("Calcium_Chloride")
    tr("Magnesium_Chloride")
    tr("Sodium_Chloride")
    tr("Potassium_Acetate")
    
    #boreholefield dialog
    tr("group")
    tr("plant_id")
    tr("boreholes")
    tr("info_boreholefield")
    tr("boreholefield_settings")
    tr("epid")
    tr("drilling_depth")
    tr("drilling_radius")
    tr("borehole_heat_resistance")
    tr("heat_resistance_between_pipe_innergrout")
    tr("heat_resistance_between_pipe_earth")
    tr("heat_resistance_between_innergrout_outergrout")
    tr("heat_resistance_between_grout_earth")
    tr("heat_resistance_between_grouting_earth")
    tr("heat_capacity_ground")
    tr("heat_transfer_coefficient_ground")
    tr("density_ground")
    tr("heat_capacity_grout")
    tr("heat_transfer_coefficient_grout")
    tr("density_grout")
    tr("radius_pipe")
    tr("thickness_pipe_wall")
    tr("heat_capacity_pipe_wall")
    tr("heat_transfer_coefficient_pipe")
    tr("liquid_type")
    tr("liquid_freezing_point")
    tr("heat_transfer_coefficient_liquid")
    tr("length_surface_casting")
    tr("heat_transfer_coefficient_surface")
    tr("density_surface")
    tr("heat_capacity_surface")
    tr("mir")
    tr("distance_borehole_boundary")
    tr("no_earthrings")
    tr("no_borehole_nodes")
    tr("total_no_nodes_z")
    tr("no_points_direction1")
    tr("no_points_direction2")
    tr("no_points_direction3")
    tr("timestep_outputs")
    tr("yearly_mean_temp")
    tr("temp_gradient_ground")
    
    #import dialogs
    tr("import_plants_or_customers_from_layer")
    tr("import_network_topology_from_layer")
    tr("network_layer")
    tr("point_layer")
    tr("extend_topology")
    tr("truncate_existing_topology")
    tr("layer_fields")
    tr("line_fields")
    tr("feature_fields")
    tr("expression")
    tr("fields")
    tr("map_layer_fields")
    tr("pipe_bundle_type_editor")
    tr("truncate_existing_layer")
    tr("extend_layer")
    
    #feature mapping dialog
    tr("title_feature_model_parameter_mapping")
    tr('info_feature_parm_mapping')
    tr('mapping_expression')
    tr('mapping_direction')
    tr('parameter_name')
    tr('model_name')
    tr('macro_name')
    
    #delete version dialog
    tr('delete_version')
    tr('ask_delete_version')

    #import project dialog
    tr('import_districts_project_directory')
    tr('import_districts_project_zip')

    #export project dialog
    tr('export_project_settings')
    tr('export')

    #add base version dialog
    tr('add_base_version')
    tr('ask_delete_version')

    #delete project dialog
    tr('delete_project')
    tr('ask_delete_project')
    
    #create new project dialog
    tr('new_districts_project')
    tr('project_name')

    #project config dialog
    tr('coordinate_system_srid')
    tr('project_configuration_settings')

    #osm dialog
    tr("drop_old_features")
    tr("osm_streets")
    tr("osm_buildings")

    #connection types dialog
    tr("connection_types")
    tr("connection_type_id")
    tr("connection_type_connections")
    
    #variables
    tr("p_ctrl")
    tr("temp")
    tr("p")
    tr("mdot")
    
    #connection bundles dialog
    tr("connection_bundles")
    tr("connection_bundle_id")
    tr("conn_bundle_type")

    #pipe bundle dialog
    tr("pipe_bundle")
    tr("pipe_bundle_id")
    tr("invest_costs")
    tr("investment_costs")
    tr("operating_costs")
    tr("operation_costs")
    tr("x_coord")
    tr("y_coord")
    tr("ambient")
    tr("bundle_type_conns")
    tr("bundle_pipes")

    #pipes dialog
    tr("pipes")
    tr("pipe_id")
    tr("pipe_construction_id")
    tr("absolute_roughness")
    tr("inner_diameter")
    tr("innerpipediameter")
    tr("piperoughnessfactor")
    tr("pipe_costs")
    tr("pipe_series")
    tr("casing_construction_id")
    tr("pipe_series_pressure_ratings")
    tr("statics_model")
    tr("statics_model_nodes")
    tr("statics_model_pipes")
    tr("statics_points")
    tr("statics_sections")
    tr("bend_class_none")
    tr("bend_class_kink")
    tr("bend_class_bend")
    tr("bend_class_elastic")
    
    #materials
    tr("thermal_conductivity_w7mkelvin")
    tr("specific_heat_j7kgkelvin")
    tr("density_kg7m3")
    tr("youngs_modulus_n7mm2")
    tr("thermal_expansion_17kelvin")
    tr("yield_strength_n7mm2")
    tr("poissons_ratio")

    #defaults dialog
    tr("defaults_layer_lines")
    tr("defaults_layer_customers")
    tr("defaults_layer_energy_plants")

    #construction dialog
    tr("constructions")
    tr("construction_id")
    tr("thickness")
    tr("pipe_layers")

    #materials dialog
    tr("material")
    tr("materials")
    tr("material_id")
    tr("thermal_conductivity")
    tr("specific_heat")
    tr("density")

    #elevation dialog
    tr("elevation_data")

    #connections dialog
    tr("connections")
    tr("connection_id")
    tr("massflow_set_asboundary_condition")
    tr("design_temperature")
    tr("design_pressure")
    tr("design_massflow")

    #import measurement data dialog
    tr("import_measurement_data_into_DB")
    tr("data_interpolation_s")
    tr("delete_data_selected_variables")
    tr("delete_data_selected_variables_present_feature_id")
    tr("data_source")
    
    #messages
    tr('no_db_connection')
    tr('no_project_selected')
    tr('no_version_selected')
    tr('no_version_loaded')
    tr('no_network_selected')
    tr('no_layer_selected')
    tr('no_item_selected')
    tr('please_enter_number_table_row')
    tr('file_not_found')
    
    #status
    tr('version_loaded')
    tr('project_loaded')
    tr('project_deleted')
    tr('db_connected')
    tr('db_disconnected')
    tr('settings_saved')
    tr('version_deleted')
    tr('import_completed')
    tr('connections_saved_successfully')
    tr('connection_types_saved_successfully')
    tr('connection_bundles_saved_successfully')
    tr('materials_saved_successfully')
    tr('constructions_saved_successfully')
    tr('pipes_saved_successfully')
    tr('pipe_bundles_saved_successfully')
    tr('data_saved_successfully')
    
    #sensors
    tr('info_sensors')
    
    
    

    
    
    
    
    