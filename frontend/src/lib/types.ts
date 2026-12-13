// TypeScript mirrors of backend/app/schemas.py

export interface Electrolyzer {
  nr: number;
  name: string | null;
}

export interface SubPlant {
  nr: number;
  name: string | null;
}

export interface FullPlant {
  id: number;
  language_id: number | null;
  name: string | null;
}

export interface Rectifier {
  nr: number;
  name: string | null;
}

export interface Transformer {
  nr: number;
  name: string | null;
}

export interface ElectrolyzerArrangement {
  id: number;
  name: string | null;
  sub_plant: string | null;
  transformer: string | null;
  rectifier: string | null;
  block: string | null;
  start_position: string | null;
  end_position: string | null;
}

export interface ReservePosition {
  id: number;
  position: string | null;
}

export interface PlantSettings {
  id: number;
  customer: string | null;
  uan: string | null;
  version: string | null;
  plant_type_raw: number | null;
  plant_type: string;
  acidified: boolean;
  language: string;
  reference_current_density: number;
  zero_voltage: number;
  date: string | null;
  /** Minutes without input before auto-logout. 0 = disabled. */
  session_idle_minutes: number;
  /** Approved price of one kilowatt-hour, in toman. */
  electricity_price_per_kw?: number | null;
  /** Company plan for unit capacity as a percent of 356.4 kA. */
  capacity_target_pct?: number | null;
  /** Cell-health score is hidden until this is on. */
  show_cell_health?: boolean;
}

export interface CorrectionFactor {
  id: number;
  reference_current_density: number | null;
  temp_correction: number | null;
  conc_correction: number | null;
}

export interface ElectrodeArea {
  id: number;
  area_m2: number | null;
}

export interface VoltageDistributionClass {
  id: number;
  lower_bound: number | null;
  upper_bound: number | null;
  label: string | null;
}

export interface Remark {
  id: number;
  date: string | null;
  author: string | null;
  category: string | null;
  text: string | null;
}

export interface PerformanceTest {
  id: number;
  date: string | null;
  plant_part: string | null;
  ce_pct: number | null;
  spc_kwh: number | null;
}

export interface GroupDefinition {
  group_nr: string;
  anode_coating: string | null;
  cathode_coating: string | null;
  membrane_type: string | null;
  gap_mm: string | null;
  remarks: string | null;
}

export interface GroupOverviewSummary {
  group_nr: string;
  defined: boolean;
  anode_coating: string | null;
  cathode_coating: string | null;
  membrane_type: string | null;
  gap_mm: string | null;
  remarks: string | null;
  active_count: number;
  inactive_count: number;
  total_count: number;
  mismatch_count: number;
  electrolyzers: string[];
}

export interface GroupOverviewRow {
  group_nr: string;
  group_anode_coating: string | null;
  group_cathode_coating: string | null;
  group_membrane_type: string | null;
  group_gap_mm: string | null;
  group_remarks: string | null;
  element_nr: string | null;
  electrolyzer: string | null;
  position: string | null;
  status: string;
  generation: string | null;
  anode_nr: string | null;
  cathode_nr: string | null;
  membrane_nr: string | null;
  anode_coating: string | null;
  cathode_coating: string | null;
  membrane_type: string | null;
  gap_mm: string | null;
  assembly_date: string | null;
  commissioning_date: string | null;
  disassembly_date: string | null;
  dol_days: number | null;
  mismatch: string[];
  remarks: string | null;
  defined: boolean;
}

export interface GroupOverviewFilters {
  group?: string;
  anode_coating?: string;
  cathode_coating?: string;
  membrane_type?: string;
  gap_mm?: string;
  status?: "active" | "inactive" | "all";
  mismatch_only?: boolean;
  q?: string;
}

export interface InspectionReason {
  id: number;
  language_id: number | null;
  code: string | null;
  reason: string | null;
  selected: boolean;
  count: number | null;
}

export interface InspectionFinding {
  id: number;
  language_id: number | null;
  code: string | null;
  text: string | null;
  selected: boolean;
  count: number | null;
}

export interface Element {
  id: number;
  element_nr: string | null;
  electrolyzer: string | null;
  position: string | null;
  group_nr: string | null;
  generation: string | null;
  anode_nr: string | null;
  cathode_nr: string | null;
  membrane_nr: string | null;
  membrane_type: string | null;
  gap_mm: string | null;
  assembly_date: string | null;
  commissioning_date: string | null;
  decommissioning_date: string | null;
  disassembly_date: string | null;
  dol_days: number | null;
  decommission_reason: string | null;
  ispb: string | null;
  anode_coating: string | null;
  anode_electrode: string | null;
  anode_shell: string | null;
  cathode_coating: string | null;
  cathode_electrode: string | null;
  cathode_shell: string | null;
  membrane_info: string | null;
  membrane_remark: string | null;
  anode_remark: string | null;
  cathode_remark: string | null;
  remarks: string | null;
  computed_dol_days: number | null;
  status: "active" | "disassembled" | "decommissioned" | "planned" | null;
}

export interface BluestarPiece {
  id: number;
  piece_nr: string;
  electrolyzer: string;
  position: string | null;
  assembly_date: string | null;
  commissioning_date: string | null;
  decommissioning_date: string | null;
  disassembly_date: string | null;
  decommission_reason: string | null;
  piece_info: string | null;
  remarks: string | null;
  element_id: number | null;
  computed_dol_days: number | null;
  status: "active" | "disassembled" | "decommissioned" | "planned" | null;
}

export interface BluestarVoltage {
  date: string | null;
  time: string | null;
  voltage: number | null;
  standardized_voltage: number | null;
}

export interface BluestarRelations {
  element: {
    id: number;
    element_nr: string | null;
    electrolyzer: string | null;
    position: string | null;
  } | null;
  voltages: BluestarVoltage[];
}

export interface InspectionReport {
  id: number;
  element_nr: string | null;
  inspection_reason: string | null;
  blister_anode_area: string | null;
  blister_periphery_top: string | null;
  blister_periphery_bottom: string | null;
  blister_periphery_side: string | null;
  blister_corners: string | null;
  folds: string | null;
  pressure_marks: string | null;
  visible_holes: string | null;
  cracks: string | null;
  blister_remarks: string | null;
  sample_cathode: boolean;
  sample_anode: boolean;
  sample_membrane: boolean;
  anode_tube_ok: boolean;
  anode_tube_remark: string | null;
  cathode_tube_ok: boolean;
  cathode_tube_remark: string | null;
  anode_spacer_ok: boolean;
  anode_spacer_remark: string | null;
  cathode_spacer_ok: boolean;
  cathode_spacer_remark: string | null;
  frame_gasket_ok: boolean;
  frame_gasket_remark: string | null;
  inspector_name: string | null;
  inspection_date: string | null;
  general_remarks: string | null;
  client: string | null;
  anode_nr: string | null;
  cathode_nr: string | null;
  membrane_nr: string | null;
  membrane_type: string | null;
  electrolyzer: string | null;
  position: string | null;
  operation_days: string | null;
  electrode_nr_anode: string | null;
  electrode_nr_cathode: string | null;
  deformation_pan: string | null;
  deformation_electrode: string | null;
  coloured_area: string | null;
  coloured_electrode: string | null;
  coloured_pan: string | null;
  deposits: string | null;
  leakage_pan: string | null;
  leakage_web: string | null;
  leakage_corner: string | null;
  leakage_outlet: string | null;
  leakage_inlet: string | null;
  leakage_pan_cathode: string | null;
  leakage_web_cathode: string | null;
  leakage_corner_cathode: string | null;
  leakage_outlet_cathode: string | null;
  leakage_inlet_cathode: string | null;
  leakage_flange: string | null;
  leakage_flange_cathode: string | null;
  signature: string | null;
  sample_cathode_note: string | null;
  sample_anode_note: string | null;
  sample_membrane_note: string | null;
  xrf_anode: string | null;
  xrf_cathode: string | null;
  xrf_anode_na: boolean;
  xrf_cathode_na: boolean;
  sign_insp_name: string | null;
  sign_insp_image: string | null;
  sign_insp_at: string | null;
  sign_insp_shift: string | null;
  sign_maint_name: string | null;
  sign_maint_image: string | null;
  sign_maint_at: string | null;
  sign_proc_name: string | null;
  sign_proc_image: string | null;
  sign_proc_at: string | null;
}

export interface InspectionHalfshellGrid {
  id: number;
  element_nr: string | null;
  grid_type: string;
  grid_data: Record<string, unknown>;
}

export interface AssemblyInspectionReport {
  id: number;
  assembly_date: string | null;
  element_nr: string | null;
  anode_nr: string | null;
  cathode_nr: string | null;
  membrane_nr: string | null;
  membrane_type: string | null;
  electrolyzer: string | null;
  position: string | null;
  group_nr: string | null;
  remarks: string | null;
  checks: Record<string, boolean>;
  check_remarks: Record<string, string>;
  spacer_thickness_anode: string | null;
  spacer_thickness_cathode: string | null;
  electrode_distance: string | null;
  sign_maint_name: string | null;
  sign_maint_image: string | null;
  sign_maint_at: string | null;
  sign_insp_name: string | null;
  sign_insp_image: string | null;
  sign_insp_at: string | null;
  sign_insp_shift: string | null;
  sign_proc_name: string | null;
  sign_proc_image: string | null;
  sign_proc_at: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface CellComponent {
  id: number;
  part_nr: string | null;
  name: string | null;
  drawing_nr: string | null;
  revision: string | null;
  parts_per_element: number | null;
  element_count: number | null;
  total_parts: number | null;
  reserve_index: number | null;
  recommended_spares: number | null;
  calculated_spares: number | null;
}

export interface Anode {
  anode_nr: string;
  assembly_group: string | null;
  component_nr: string | null;
  customer_drawing_nr: string | null;
  manufacturer: string | null;
  manufacturer_order_nr: string | null;
  manufacturer_drawing_nr: string | null;
  manufacturer_date: string | null;
  tank: string | null;
  contact_strip: string | null;
  electrode_support: string | null;
  electrode_shape: string | null;
  coating: string | null;
  baffle_plate: string | null;
  downcomer: string | null;
  inlet_system: string | null;
  standpipe_diameter: string | null;
  flange_width: string | null;
  received_date: string | null;
  remarks: string | null;
  decommission_date: string | null;
  batch: string | null;
  generation: string | null;
}

export interface Cathode {
  cathode_nr: string;
  assembly_group: string | null;
  component_nr: string | null;
  customer_drawing_nr: string | null;
  manufacturer: string | null;
  manufacturer_order_nr: string | null;
  manufacturer_drawing_nr: string | null;
  manufacturer_date: string | null;
  tank: string | null;
  contact_strip: string | null;
  electrode_support: string | null;
  electrode_shape: string | null;
  coating: string | null;
  inlet_system: string | null;
  standpipe_diameter: string | null;
  flange_width: string | null;
  received_date: string | null;
  remarks: string | null;
  decommission_date: string | null;
  batch: string | null;
  generation: string | null;
}

export interface Membrane {
  membrane_nr: string;
  membrane_type: string | null;
  received_date: string | null;
  remarks: string | null;
  decommission_date: string | null;
  batch: string | null;
}

export interface AnodeMaintenance {
  id: number;
  anode_nr: string | null;
  date: string | null;
  finding: string | null;
  action: string | null;
  dispatch_date: string | null;
  return_date: string | null;
}

export interface CathodeMaintenance {
  id: number;
  cathode_nr: string | null;
  date: string | null;
  finding: string | null;
  action: string | null;
  dispatch_date: string | null;
  return_date: string | null;
}

export interface MembraneMaintenance {
  id: number;
  membrane_nr: string | null;
  date: string | null;
  repair_work: string | null;
}

export interface AnodeRecoating {
  id: number;
  anode_nr: string | null;
  coating_nr: string | null;
  dispatch_date: string | null;
  return_date: string | null;
  manufacturer: string | null;
  recoating_number: string | null;
  remarks: string | null;
  warranty_months: number | null;
  warranty_start: string | null;
  prior_service_days: number | null;
}

export interface CathodeRecoating {
  id: number;
  cathode_nr: string | null;
  dispatch_date: string | null;
  return_date: string | null;
  manufacturer: string | null;
  remarks: string | null;
  warranty_months: number | null;
  warranty_start: string | null;
  prior_service_days: number | null;
}

export interface AnodeCoatingCheck {
  id: number;
  anode_nr: string | null;
  coating_nr: string | null;
  dol_days: number | null;
  check_date: string | null;
  inspector: string | null;
  residual_thickness: number | null;
  potential: number | null;
  remarks: string | null;
}

export interface CathodeCoatingCheck {
  id: number;
  cathode_nr: string | null;
  check_date: string | null;
  inspector: string | null;
  residual_thickness: number | null;
  potential: number | null;
  remarks: string | null;
}

export interface ShutdownCategory {
  id: number;
  category: string | null;
}

export interface ShutdownType {
  id: number;
  name: string | null;
}

export interface ShutdownCause {
  id: number;
  language_id: number | null;
  code: string | null;
  cause: string | null;
  category: string | null;
}

export interface Shutdown {
  nr: number;
  plant_part: string | null;
  shutdown_time: string | null;
  startup_time: string | null;
  remarks: string | null;
  code: string | null;
  category: string | null;
  shutdown_type: string | null;
  cause: string | null;
  ka_before_trip: number | null;
  ka_after_trip: number | null;
  lost_load: number | null;
  lost_production: number | null;
  mtbf_days: number | null;
  duration_hours: number | null;
}

export interface ElectrolyzerNormalization {
  id: number;
  normalization_nr: number | null;
  electrolyzer: string | null;
  date: string | null;
  time: string | null;
  total_current: number | null;
  /** Access Cc [%] in many plant DBs (legacy column name). */
  reference_current_density: number | null;
  anolyte_temp: number | null;
  catholyte_temp: number | null;
  zero_voltage: number | null;
  total_voltage: number | null;
  element_count: number | null;
  rack_a_avg: number | null;
  rack_b_avg: number | null;
  catholyte_conc: number | null;
  cl2_pct: number | null;
  h2_pct: number | null;
  delta_p: number | null;
}

export interface VoltageReading {
  id: number;
  normalization_nr: number | null;
  electrolyzer: string | null;
  position: string | null;
  element_nr: string | null;
  date: string | null;
  time: string | null;
  voltage: number | null;
  voltage_prev: number | null;
  standardized_voltage: number | null;
}

/** Access tblEingabeUnElement / frmEingabeUnElement */
export interface VoltageUnElementInput {
  id: number;
  electrolyzer: string | null;
  position: string | null;
  date: string | null;
  time: string | null;
  total_current: number | null;
  naoh_pct: number | null;
  anolyte_temp: number | null;
  catholyte_temp: number | null;
  voltage: number | null;
}

/** Access tblEingabeUnGruppe / frmEingabeUnGruppe */
export interface VoltageUnGroupInput {
  id: number;
  group_nr: string | null;
  date: string | null;
  time: string | null;
  total_current: number | null;
  naoh_pct: number | null;
  anolyte_temp: number | null;
  catholyte_temp: number | null;
  total_voltage: number | null;
  element_count: number | null;
}

export interface CurrentEfficiencyEntry {
  id: number;
  scope: string;
  scope_ref: string | null;
  position: string | null;
  date: string | null;
  value_pct: number | null;
}

export interface AnalysisSample {
  id: number;
  analysis_type: string;
  scope: string;
  electrolyzer: string | null;
  position: string | null;
  group_nr: string | null;
  sub_plant: string | null;
  date: string | null;
  time: string | null;
  parameters: Record<string, number | string>;
}

export interface ElectrodeSegregation {
  id: number;
  serial_nr: string;
  electrode_kind: string | null;
  company: string | null;
  service_life: string | null;
  install_date: string | null;
  decommission_date: string | null;
  disassemble_date: string | null;
  inspection_date: string | null;
  xrf: string | null;
  pair_serial_nr: string | null;
  pair_xrf: string | null;
  decommission_voltage: number | null;
  decommission_ka: number | null;
  decommission_temp: number | null;
  voltage_quality: string | null;
  warranty: string | null;
  coating_quality: string | null;
  decision: string | null;
  problems: string | null;
  segregation: string | null;
  pallet: string | null;
  inspection_form_serial: string | null;
  remarks: string | null;
  /** Derived from the decision text (Element Workflow flowchart); not stored. */
  flow_outcome?: string | null;
  flow_destination?: string | null;
  flow_vendor?: string | null;
}

export interface DashboardVoltageStats {
  plant_total_voltage: number | null;
  plant_total_ka: number | null;
  plant_power_kw?: number | null;
  plant_power_kw_7d?: number | null;
  plant_power_kw_30d?: number | null;
  plant_energy_kwh_24h: number | null;
  plant_energy_kwh_7d?: number | null;
  plant_energy_kwh_30d?: number | null;
  report_date?: string | null;
  online_count?: number;
  shift_supervisor?: string | null;
  shift_rotation?: string | null;
  shift_persons?: string | null;
  trains?: {
    train: string;
    on?: boolean | null;
    ka?: number | null;
    in_service?: number | null;
    ton_per_hour?: number | null;
  }[];
  cell_count: number;
  ok_count: number;
  warning_count: number;
  danger_count: number;
  health_pct: number | null;
  max_voltage: number | null;
  max_electrolyzer?: string | null;
  max_position?: string | null;
  max_element_nr?: string | null;
  max_electrolyzer_ka?: number | null;
  avg_voltage: number | null;
  danger_limit: number;
  cell_gauge_max: number;
  electrolyzers: {
    electrolyzer: string;
    cell_count: number;
    total_voltage: number | null;
    avg_voltage: number | null;
    max_voltage: number | null;
    current_ka?: number | null;
    energy_kwh_24h?: number | null;
    online?: boolean;
    danger_count?: number;
    warning_count?: number;
  }[];
  alerts?: {
    electrolyzer: string;
    position: string | null;
    element_nr: string | null;
    voltage: number;
    severity: "danger" | "warning";
  }[];
}

export interface DashboardStats {
  customer: string | null;
  uan: string | null;
  plant_type: string | null;
  counts: {
    electrolyzers: number;
    elements_total: number;
    elements_active: number;
    anodes: number;
    cathodes: number;
    membranes: number;
    shutdowns: number;
    inspections: number;
    analysis_samples: number;
    voltage_readings: number;
  };
  voltage?: DashboardVoltageStats | null;
}

export interface DolStatBucket {
  number: number;
  dol: { min: number | null; max: number | null; avg: number | null; std: number | null };
}

export interface DolByMembraneType {
  membrane_type: string;
  total?: number;
  without_dol?: number;
  active: number | DolStatBucket;
  passive: number | DolStatBucket;
  combined?: DolStatBucket;
  active_count?: number;
  passive_count?: number;
  total_dol_days: number;
}

export interface MetricStats {
  min: number | null;
  max: number | null;
  avg: number | null;
  std: number | null;
  count?: number;
}

export interface AveragePowerStats {
  date_from?: string | null;
  date_till?: string | null;
  basis?: string;
  rows: Array<{
    electrolyzer: string;
    records: number;
    i: MetricStats;
    un: MetricStats;
    ce: MetricStats;
    spc: MetricStats;
  }>;
  plant_total: {
    i: { avg: number | null; std: number | null };
    un: { avg: number | null; std: number | null };
    ce: { avg: number | null; std: number | null };
    spc: { avg: number | null; std: number | null };
  };
}

export interface GroupStat {
  group_nr: string;
  element_count: number;
  anode_coating: string | null;
  cathode_coating: string | null;
  membrane_type: string | null;
  gap_mm: string | null;
}

/** Access Statistics → Groups Un masks */
export interface GroupVoltageStat {
  group_nr: string;
  electrolyzer: string | null;
  readings: number;
  un_min: number | null;
  un_max: number | null;
  un_avg: number | null;
  un_std: number | null;
  anode_coating: string | null;
  cathode_coating: string | null;
  membrane_type: string | null;
  gap_mm: string | null;
}

export interface GroupVoltageReport {
  mode: string;
  date: string | null;
  electrolyzer: string | null;
  rows: GroupVoltageStat[];
}

export interface ShutdownSummary {
  total_shutdowns: number;
  total_hours?: number;
  by_category: { category: string; count: number; total_hours: number }[];
  by_reason?: {
    code: string | null;
    cause: string | null;
    category: string | null;
    count: number;
    total_hours: number;
  }[];
}

export interface VoltageDistribution {
  electrolyzer?: string | null;
  date?: string | null;
  date_from?: string | null;
  date_till?: string | null;
  ui_min?: number;
  ui_max?: number;
  step?: number;
  total_readings: number;
  class_sum?: number;
  buckets: { label: string | null; lower_bound: number | null; upper_bound: number | null; count: number }[];
  rows?: {
    electrolyzer: string | null;
    position: string | null;
    date: string | null;
    time: string | null;
    i_total: number | null;
    i_density: number | null;
    co_pct: number | null;
    t_an: number | null;
    t_ca: number | null;
    tm: number | null;
    ui: number | null;
    un: number | null;
    class_label: string | null;
    element_nr: string | null;
  }[];
}

export interface HighDeviation {
  electrolyzer?: string | null;
  date?: string | null;
  date_from?: string | null;
  date_till?: string | null;
  average: number | null;
  threshold_pct?: number | null;
  threshold_mv?: number | null;
  flagged: {
    electrolyzer: string | null;
    position: string | null;
    element_nr: string | null;
    date?: string | null;
    voltage?: number | null;
    standardized_voltage: number | null;
    value?: number | null;
    deviation_pct: number | null;
    deviation_mv?: number | null;
  }[];
}

export interface ElementVoltageSnapshot {
  electrolyzer: string;
  date: string | null;
  date_from?: string | null;
  date_till?: string | null;
  count: number;
  average: number | null;
  min: number | null;
  max: number | null;
  rows: {
    date?: string | null;
    position: string | null;
    element_nr: string | null;
    voltage: number | null;
    standardized_voltage: number | null;
    value: number;
  }[];
}

export interface ReportSummary {
  electrolyzer_filter: string | null;
  generated_at: string;
  counts: {
    active_elements: number;
    total_elements: number;
    shutdowns: number;
    voltage_readings: number;
    current_efficiency_entries: number;
  };
  voltage_stats: { count: number; mean: number; min: number; max: number; stdev: number } | null;
  voltage_outliers: { label: string; value: number; z_score: number }[];
  shutdown_stats: {
    total: number;
    total_hours: number;
    avg_duration_hours: number | null;
    by_category: { category: string; count: number; total_hours: number }[];
  };
  current_efficiency_stats: { count: number; mean: number; min: number; max: number } | null;
  dol_stats: { count: number; mean_days: number | null; min_days: number | null; max_days: number | null };
  recent_shutdowns: {
    nr: number;
    plant_part: string | null;
    category: string | null;
    cause: string | null;
    shutdown_time: string | null;
    startup_time: string | null;
  }[];
}

export interface ReportTrends {
  voltage_trend: { period: string; avg_voltage: number; count: number }[];
  shutdown_trend: { period: string; count: number; total_hours: number }[];
}

export interface SearchResults {
  elements: Record<string, unknown>[];
  anodes: Record<string, unknown>[];
  cathodes: Record<string, unknown>[];
  membranes: Record<string, unknown>[];
  shutdowns: Record<string, unknown>[];
  inspections: Record<string, unknown>[];
  segregations?: Record<string, unknown>[];
}

export interface AnalysisMeta {
  types: string[];
  parameter_units: Record<string, Record<string, string>>;
}

// ---------------------------------------------------------------- Auth / Users
export type PermissionLevel = "none" | "view" | "edit";
export type UserRole = "admin" | "user" | "visitor";

export interface AuthUser {
  id: number;
  username: string;
  full_name: string | null;
  role: UserRole;
  role_id?: number | null;
  role_name?: string | null;
  is_active: boolean;
  created_at: string;
  permissions: Record<string, PermissionLevel>;
  auth_source?: "local" | "ad";
  /** From plant settings; minutes of inactivity before auto-logout. 0 = off. */
  session_idle_minutes?: number;
  /** Signed in on the demo database. Writes do not reach the plant database. */
  demo?: boolean;
}

export type UserAccount = AuthUser;

export interface AppRole {
  id: number;
  name: string;
  description: string | null;
  is_system: boolean;
  created_at: string;
  permissions: Record<string, PermissionLevel>;
  user_count: number;
}

export interface AuditLog {
  id: number;
  created_at: string;
  user_id: number | null;
  username: string | null;
  user_role: string | null;
  action: string;
  resource: string | null;
  resource_id: string | null;
  method: string | null;
  path: string | null;
  status_code: number | null;
  ip_address: string | null;
  user_agent: string | null;
  summary: string | null;
  before_data: unknown;
  after_data: unknown;
  changes: unknown;
  request_body: unknown;
  success: boolean;
}

export interface AuditLogListResponse {
  total: number;
  items: AuditLog[];
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
}

// ---------------------------------------------------------------- Backup
export interface BackupSettings {
  id: number;
  enabled: boolean;
  time: string;
  days_of_week: string;
  retention_count: number;
  last_run_at: string | null;
  last_run_status: "success" | "error" | null;
  last_run_message: string | null;
  next_run_at: string | null;
}

export interface BackupFileInfo {
  filename: string;
  size_bytes: number;
  created_at: string;
}

// ---------------------------------------------------------------- Voltage sync (ARIAORMS)
export interface VoltageSyncSettings {
  id: number;
  enabled: boolean;
  watch_dir: string | null;
  poll_seconds: number;
  source_url: string | null;
  username: string | null;
  password_set: boolean;
  daily_time: string;
  lookback_days: number;
  last_run_at: string | null;
  last_run_status: "success" | "error" | null;
  last_run_message: string | null;
  resolved_watch_dir: string | null;
  watched_file_count: number;
  next_run_at: string | null;
  shift_report_enabled: boolean;
  shift_report_url: string | null;
  shift_report_times: string | null;
  shift_last_run_at: string | null;
  shift_last_status: "success" | "error" | "empty" | null;
  shift_last_message: string | null;
  shift_next_run_at: string | null;
}

export interface VoltageSyncRunResult {
  ok: boolean;
  files_scanned: number;
  files_applied: number;
  rows_upserted: number;
  message: string;
  details: Record<string, unknown>[];
  mode?: string | null;
}

// ---------------------------------------------------------------- AriaLims sync (lab analyses)
export interface AriaLimsCatalogItem {
  analysis_type: string;
  path: string;
  description: string;
  status: string;
}

export interface AriaLimsSyncSettings {
  id: number;
  enabled: boolean;
  base_url: string | null;
  username: string | null;
  password_set: boolean;
  api_token_set: boolean;
  daily_time: string;
  lookback_days: number;
  start_mode: AriaLimsStartMode | null;
  start_date: string | null;
  end_mode: AriaLimsEndMode | null;
  end_date: string | null;
  analysis_types: string | null;
  last_run_at: string | null;
  last_success_at: string | null;
  last_run_status: string | null;
  last_run_message: string | null;
  next_run_at: string | null;
  scheduled_window: string[];
  manual_window: string[];
  contract_ready: boolean;
  catalog: AriaLimsCatalogItem[];
}

export type AriaLimsStartMode = "lookback" | "last_success" | "fixed";
export type AriaLimsEndMode = "auto" | "yesterday" | "today" | "fixed";

export interface AriaLimsSyncRunResult {
  ok: boolean;
  mode?: string | null;
  files_scanned: number;
  files_applied: number;
  rows_upserted: number;
  message: string;
  details: Record<string, unknown>[];
  catalog?: AriaLimsCatalogItem[];
  date_from?: string | null;
  date_to?: string | null;
  contract_ready?: boolean;
}

export interface AriaLimsSamplingPoint {
  id: number;
  scid: number;
  name: string | null;
  analysis_type: string;
  scope: string;
  electrolyzer: string | null;
  position: string | null;
  group_nr: string | null;
  sub_plant: string | null;
  parameter_map: Record<string, string>;
  enabled: boolean;
}

export interface AriaLimsPreview {
  scid: number;
  name: string | null;
  date_from: string;
  date_to: string;
  received: number;
  analyses: { name: string; unit: string }[];
  rows: Record<string, unknown>[];
  mapped: boolean;
}

export interface AriaLimsTestResult {
  ok: boolean;
  status_code: number | null;
  path_tried: string | null;
  message: string;
  payload_preview: string | null;
}

// ---------------------------------------------------------------- Monitoring / alerts
export type AlertSeverity = "ok" | "warning" | "danger" | "info" | "unknown";
export type AlertStatus = "open" | "acknowledged" | "resolved";

export interface AlertRule {
  id: number;
  name: string;
  metric: string;
  operator: string;
  warning_threshold: number | null;
  danger_threshold: number | null;
  electrolyzer: string | null;
  enabled: boolean;
  notify: boolean;
  description: string | null;
}

export interface AlertEvent {
  id: number;
  rule_id: number | null;
  fingerprint: string;
  severity: AlertSeverity;
  category: string;
  metric: string;
  title: string;
  message: string | null;
  electrolyzer: string | null;
  position: string | null;
  element_nr: string | null;
  component_ref: string | null;
  value: number | null;
  threshold: number | null;
  reading_date: string | null;
  reading_time: string | null;
  status: AlertStatus;
  created_at: string;
  updated_at: string;
  acknowledged_at: string | null;
  resolved_at: string | null;
}

export interface AlertSummary {
  open_danger: number;
  open_warning: number;
  open_info: number;
  open_total: number;
  acknowledged: number;
  resolved_today: number;
}

export interface MonitoringCellStatus {
  electrolyzer: string;
  position: string;
  element_nr: string | null;
  anode_nr: string | null;
  cathode_nr: string | null;
  membrane_nr?: string | null;
  membrane_type?: string | null;
  voltage: number | null;
  standardized_voltage: number | null;
  reading_date: string | null;
  reading_time: string | null;
  severity: AlertSeverity;
  threshold: number | null;
  live?: boolean;
}

export interface MonitoringElectrolyzerBlock {
  electrolyzer: string;
  reading_date: string | null;
  reading_time: string | null;
  cell_count: number;
  ok_count: number;
  warning_count: number;
  danger_count: number;
  max_voltage: number | null;
  avg_voltage: number | null;
  total_voltage: number | null;
  current_ka: number | null;
  power_kw: number | null;
  energy_kwh_24h: number | null;
  energy_kwh_30d: number | null;
  online?: boolean;
  racks?: {
    id: string;
    start: number;
    end: number;
    cell_count: number;
    total_voltage: number | null;
    avg_voltage: number | null;
    power_kw: number | null;
    energy_kwh_24h: number | null;
    energy_kwh_30d: number | null;
  }[];
  cells: MonitoringCellStatus[];
}

export interface MonitoringComponentIssue {
  kind: string;
  severity: AlertSeverity;
  electrolyzer: string | null;
  position: string | null;
  element_nr: string | null;
  component_ref: string | null;
  detail: string;
}

export interface MonitoringSnapshot {
  generated_at: string;
  summary: AlertSummary;
  voltage: {
    cell_count: number;
    ok_count: number;
    warning_count: number;
    danger_count: number;
    max_voltage: number | null;
    electrolyzer_count: number;
    active_elements: number;
    anode_count: number;
    cathode_count: number;
    component_issue_count: number;
    current_ka?: number | null;
    power_kw?: number | null;
    energy_kwh_24h?: number | null;
    energy_kwh_30d?: number | null;
  };
  electrolyzers: MonitoringElectrolyzerBlock[];
  component_issues: MonitoringComponentIssue[];
  recent_alerts: AlertEvent[];
}

// ---------------------------------------------------------------------------
// Element management dashboard
// ---------------------------------------------------------------------------

export type ElementStage =
  | "in_service"
  | "installed"
  | "decommissioned"
  | "awaiting_disassembly"
  | "disassembled"
  | "awaiting_assembly"
  | "assembling"
  | "awaiting_qc"
  | "ready";

export type ManualElementStage = "awaiting_disassembly" | "awaiting_assembly" | "assembling" | "awaiting_qc" | "ready";
export type LifeStatus = "ok" | "warning" | "expired" | "unknown";

export interface ElementDashSettings {
  anode_life_days: number | null;
  cathode_life_days: number | null;
  membrane_life_days: number | null;
  warn_percent: number;
  coating_thickness_min: number | null;
  shop_queue_days: number;
}

export interface PipelineItem {
  element_nr: string;
  key: string;
  row_id: number | null;
  state: ElementStage;
  base_state: string;
  source: "derived" | "manual" | "inspection" | "auto";
  electrolyzer: string | null;
  position: string | null;
  group_nr: string | null;
  anode_nr: string | null;
  cathode_nr: string | null;
  membrane_nr: string | null;
  membrane_type: string | null;
  assembly_date: string | null;
  commissioning_date: string | null;
  decommissioning_date: string | null;
  disassembly_date: string | null;
  decommission_reason: string | null;
  since: string | null;
  days_in_state: number | null;
  dol: number | null;
  note: string | null;
  updated_by: string | null;
  /** ISO date a stage was recorded, when known (shop move, inspection, or Assembly Data). */
  stage_dates?: Partial<Record<ElementStage, string | null>>;
}

export interface ShopList {
  counts: Record<ElementStage | "total" | "assembled", number>;
  items: PipelineItem[];
  truncated: boolean;
}

export type FlowNode =
  | "reusable_good"
  | "reusable_medium"
  | "reusable_open"
  | "rate_off"
  | "coating_warranty"
  | "coating_no_warranty"
  | "mechanical_warranty"
  | "mechanical_no_warranty"
  | "undecided";

export type FlowIssue =
  | "decommission_no_reason"
  | "disassembled_no_decision"
  | "warranty_no_vendor"
  | "rate_off_installed"
  | "problem_installed"
  | "warehouse_ok_but_not_reusable"
  | "warehouse_bad_but_reusable";

export interface FlowOverview {
  elements: Record<ElementStage | "healthy_kept", number>;
  electrodes: Record<FlowNode, { anode: number; cathode: number; total: number }>;
  vendors: { vendor: string; count: number }[];
  at_coater: number;
  issues: Record<FlowIssue, number>;
  recent_days: number;
}

export interface FlowItem {
  kind: "anode" | "cathode";
  serial: string;
  key: string;
  element_nr: string | null;
  installed: boolean;
  node: FlowNode | null;
  outcome: string;
  quality: string | null;
  warranty: boolean | null;
  vendor: string | null;
  destination: string;
  steps: string[];
  date: string | null;
  decision: string | null;
  segregation: string | null;
  problems: string | null;
  pallet: string | null;
  bucket: string | null;
  at_coater: boolean;
  resolved: boolean;
  current: boolean;
  detail: string | null;
}

export interface FlowList {
  node: string;
  total: number;
  items: FlowItem[];
  truncated: boolean;
}

export interface ShopEvent {
  id: number;
  element_nr: string;
  from_stage: string | null;
  to_stage: string;
  note: string | null;
  user: string | null;
  at: string | null;
}

export interface LifeLogItem {
  at: string;
  kind: "life" | "shop" | "workflow" | string;
  title: string;
  detail: string | null;
  actor: string | null;
}

export interface PartsLifeSummary {
  total: number;
  installed: number;
  in_service: number;
  warehouse: number;
  warning: number;
  expired: number;
  installed_warning: number;
  installed_expired: number;
  installed_ok: number;
  installed_known: number;
  due_30: number;
  due_90: number;
  due_180: number;
  buckets: Record<string, number>;
}

export interface LifeBin {
  label: string;
  installed: number;
  warehouse: number;
}

export interface DashPart {
  kind: "anode" | "cathode" | "membrane";
  serial: string;
  key: string;
  bucket: string;
  reason: string;
  installed: boolean;
  in_service: boolean;
  element_nr: string | null;
  last_element_nr: string | null;
  electrolyzer: string | null;
  position: string | null;
  commissioning_date: string | null;
  runs: number;
  total_dol: number | null;
  coating_dol: number | null;
  life_limit: number | null;
  life_pct: number | null;
  life_status: LifeStatus;
  life_left: number | null;
  // electrodes
  recoat_count?: number;
  last_coating_return?: string | null;
  residual_thickness?: number | null;
  last_check_date?: string | null;
  coating?: string | null;
  manufacturer?: string | null;
  at_coater?: boolean;
  coater?: string | null;
  send_no?: string | null;
  dispatch_date?: string | null;
  days_away?: number | null;
  wh_status?: string | null;
  // membranes
  membrane_type?: string | null;
  maintenance_count?: number;
  reasons?: string[];
}

export interface PartsResponse {
  kind: "anode" | "cathode" | "membrane";
  limit_days: number | null;
  warn_percent: number;
  summary: PartsLifeSummary;
  histogram: LifeBin[];
  matched: number;
  items: DashPart[];
  truncated: boolean;
}

export type CellStatus = "ok" | "conflict" | "stale";

export interface CellElement {
  element_nr: string;
  state: ElementStage;
  group_nr: string | null;
  anode_nr: string | null;
  cathode_nr: string | null;
  membrane_nr: string | null;
  commissioning_date: string | null;
  dol: number | null;
}

export interface CellSlot {
  electrolyzer: string;
  position: number;
  status: CellStatus;
  elements: CellElement[];
}

export interface CellElectrolyzerRow {
  electrolyzer: string;
  capacity: number;
  empty: number;
  occupied: number;
  conflict: number;
  stale: number;
  in_service: number;
}

export interface CellSummary {
  capacity: number;
  occupied_cells: number;
  empty_cells: number;
  elements_placed: number;
  conflict_cells: number;
  stale_cells: number;
  multi_cell_elements: number;
  unplaced: number;
  out_of_range: number;
  problems: number;
}

export interface CellTrain {
  train: string;
  electrolyzers: CellElectrolyzerRow[];
}

export interface CellCheck {
  summary: CellSummary;
  trains: CellTrain[];
  problems: { cell: string; status: CellStatus; elements: string[] }[];
  multi_cell: { element_nr: string; cells: string[] }[];
}

export interface CellsOverview {
  generated_at: string;
  summary: CellSummary;
  trains: CellTrain[];
  cells: CellSlot[];
  multi_cell: { element_nr: string; cells: string[] }[];
}

export interface BoardPiece {
  kind?: string | null;
  serial?: string | null;
  date?: string | null;
  element_nr?: string | null;
  reason?: string | null;
  company?: string | null;
  days?: number | null;
}

export interface BoardList {
  anode: number;
  cathode: number;
  total: number;
  shown: number;
  items: BoardPiece[];
}

export interface BoardPallet {
  batch_id?: number;
  code: string;
  pallet_no: number;
  status: string;
  company?: string | null;
  anodes: string[];
  cathodes: string[];
  anode_count: number;
  cathode_count: number;
}

export interface ElementBoard {
  ready_send: BoardList;
  ready_send_coating?: BoardList;
  ready_send_mechanical?: BoardList;
  stock?: BoardList;
  stock_good?: BoardList;
  stock_medium?: BoardList;
  stock_open?: BoardList;
  disassembled: BoardList;
  rate_off: BoardList;
  awaiting_check: BoardList;
  at_coater: BoardList;
  membranes: { stock: number; installed: number; shown: number; items: { type: string; count: number }[] };
  pallets: BoardPallet[];
  shipments?: BoardPallet[];
}

export interface ElementDashOverview {
  generated_at: string;
  cell_check?: CellCheck;
  capacity: number;
  counts: Record<ElementStage | "total", number>;
  in_plant: number;
  occupancy_pct: number | null;
  recently_disassembled: number;
  oldest_waiting: { element_nr: string; state: ElementStage; days_in_state: number | null; since: string | null; note: string | null }[];
  parts: Record<"anode" | "cathode" | "membrane", { summary: PartsLifeSummary; histogram: LifeBin[] }>;
  coating: Record<"anode" | "cathode", CoatingSummary>;
  workshop?: WorkshopSheet;
  alerts: { danger: number; warning: number; info: number };
  by_electrolyzer: { electrolyzer: string; cells: number; capacity: number }[];
  monthly_flow: { month: string; assembled: number; commissioned: number; decommissioned: number; disassembled: number; segregated?: number }[];
  board?: ElementBoard;
  events: ShopEvent[];
  settings: ElementDashSettings;
}

export interface WorkshopStock {
  usable: number;
  rate_off: number;
  awaiting_check: number;
  ready_dispatch: number;
  train_lm: number;
  coated: { vendor: string; count: number }[];
}

export interface WorkshopSheet {
  assembled_total: number;
  assembled_pairs: { anode: string; cathode: string; count: number }[];
  assembled_membranes: { type: string; count: number }[];
  awaiting_disassembly: number;
  anode: WorkshopStock;
  cathode: WorkshopStock;
  coating_companies: { company: string; anode_open: number; anode_returned: number; cathode_open: number; cathode_returned: number }[];
  membrane_stock: number;
  membrane_types: { type: string; count: number }[];
  membrane_used?: { total: number; types: { type: string; count: number }[] };
  membrane_store?: { total: number; types: { type: string; count: number }[] };
}

export interface CoatingSummary {
  pieces: number;
  recoated_pieces: number;
  recoat_jobs: number;
  never_recoated: number;
  at_coater: number;
  pending_check: number;
  candidates: number;
  installed_due: number;
  avg_turnaround_days: number | null;
  max_days_away: number;
  thin_threshold: number | null;
}

export interface CoatingOverview {
  kind: "anode" | "cathode";
  summary: CoatingSummary;
  times: { label: string; pieces: number }[];
  by_year: { year: number; sent: number; returned: number }[];
  monthly: { month: string; sent: number; returned: number }[];
  coaters: { coater: string; jobs: number; returned: number; open: number; avg_days: number | null }[];
  at_coater: DashPart[];
  pending_check: DashPart[];
  candidates: DashPart[];
  installed_due: DashPart[];
  truncated: boolean;
  limit: number | null;
}

export interface InstalledPart {
  serial: string | null;
  life_pct: number | null;
  life_status: LifeStatus;
  dol: number | null;
}

export interface InstalledElement {
  element_nr: string;
  state: ElementStage;
  electrolyzer: string | null;
  position: string | null;
  group_nr: string | null;
  commissioning_date: string | null;
  dol: number | null;
  days_in_state: number | null;
  anode: InstalledPart;
  cathode: InstalledPart;
  membrane: InstalledPart;
}

export interface InstalledOverview {
  summary: {
    cells: number;
    in_service: number;
    anodes: number;
    cathodes: number;
    membranes: number;
    missing: Record<"anode" | "cathode" | "membrane", number>;
    duplicates: Record<"anode" | "cathode" | "membrane", number>;
    capacity: number;
  };
  duplicates: Record<"anode" | "cathode" | "membrane", string[]>;
  by_electrolyzer: {
    electrolyzer: string;
    cells: number;
    in_service: number;
    anodes: number;
    cathodes: number;
    membranes: number;
    capacity: number;
  }[];
  elements: InstalledElement[];
}

export interface AuditRelation {
  name: string;
  group: string;
  label: string;
  child: string;
  parent: string;
  severity: "error" | "warning" | "info";
  ok_rows: number;
  spelling_values: number;
  spelling_rows: number;
  orphan_values: number;
  orphan_rows: number;
  spelling: { value: string; should_be: string; rows: number }[];
  orphans: { value: string; rows: number }[];
  fixable: boolean;
  status: "ok" | "error" | "warning" | "info";
}

export interface AuditSummary {
  relations: number;
  relations_ok: number;
  relations_with_problems: number;
  spelling_rows: number;
  orphan_rows: number;
  fixable: number;
  id_links_broken: number;
  consistency_issues: number;
}

export interface AuditReport {
  summary: AuditSummary;
  relations: AuditRelation[];
  id_links: {
    label: string;
    child: string;
    parent: string;
    broken_values: number;
    broken_rows: number;
    examples: string[];
    status: string;
  }[];
  consistency: { name: string; label: string; count: number; examples: string[]; status: string; fixable?: boolean }[];
}

export interface AuditRepairResult {
  changed: { name: string; label: string; renamed_rows: number; created_masters: number }[];
  renamed_rows: number;
  created_masters: number;
  masters_filled: number;
  after: AuditSummary;
}
