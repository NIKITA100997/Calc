import axios from 'axios'

// 2026-10-29 - raньше был захардкожен 'http://127.0.0.1:8010'. Если
// страница открыта как "localhost:5174" (а не "127.0.0.1:5174"), браузер
// на этой машине резолвил "localhost" в IPv6 (::1), и запрос к явному
// IPv4-адресу 127.0.0.1 ловил "Network Error". Берём хост страницы - так
// адрес backend обычно совпадает с тем, как реально открыли фронтенд
// (127.0.0.1/IP в локальной сети) - НО "localhost" принудительно
// подменяем на "127.0.0.1": backend слушает 0.0.0.0 (IPv4), а "localhost"
// у части браузеров/ОС резолвится в IPv6 (::1), который 0.0.0.0 не
// покрывает - без этой подмены ошибка могла вернуться, даже если backend
// исправно работает (проверено curl с этой же машины - сервер отвечает,
// а страница на "localhost" всё равно не достучится до него).
const pageHost = window.location.hostname || '127.0.0.1'
const targetHost = pageHost === 'localhost' ? '127.0.0.1' : pageHost
const apiPort = import.meta.env.VITE_API_PORT || '8010'
// На собранном приложении API идёт с того же порта; в dev-режиме можно переопределить API-порт.
export const API_BASE = window.location.port === apiPort ? '' : `http://${targetHost}:${apiPort}`

export const api = axios.create({ baseURL: API_BASE })

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('calc_dev_token')
  if (token) {
    config.headers = config.headers ?? {}
    config.headers.Authorization = `Bearer ${token}`
  }
  if (config.url?.startsWith('/api/calc/entrance')) {
    config.headers = config.headers ?? {}
    config.headers['X-Company-Code'] = 'entrance_interior'
  }
  return config
})

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem('calc_dev_token')
      localStorage.removeItem('calc_dev_user')
      if (window.location.pathname !== '/login') {
        window.location.href = '/login'
      }
    }
    return Promise.reject(error)
  }
)

export interface UserPermissions {
  view_prod_calc?: boolean
  view_cutting_layout?: boolean
  view_history_archive?: boolean
  edit_prices?: boolean
  merge_orders?: boolean
  manage_users?: boolean
  label?: string
}

export interface CompanyAccess {
  code: 'fire_doors' | 'entrance_interior' | string
  name: string
  role: string
  permissions: Record<string, boolean>
  role_permissions?: Record<string, boolean>
  permission_overrides?: Record<string, boolean>
}

export interface User {
  id: number
  username: string
  full_name: string
  role: string
  permissions?: UserPermissions
  platform_admin?: boolean
  companies?: CompanyAccess[]
}

export interface VariableEntry {
  key: string
  label: string
  group: string
  bound_cells: string[]
}

export interface PrintableField {
  row: number
  label_cell: string | null
  default_label: string
  value_cell: string | null
  kind: 'variable' | 'auto'
  variable_key?: string | null
  group: string
}

export interface FieldsResponse {
  fields: PrintableField[]
  section_order: string[]
}

export interface Binding {
  id: number
  cell_ref: string
  variable_key: string
  prefix: string
  suffix: string
  active: number
}

export async function login(username: string, password: string) {
  const form = new URLSearchParams()
  form.set('username', username)
  form.set('password', password)
  const { data } = await api.post('/api/auth/login', form, {
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
  })
  return data as { access_token: string; user: User }
}

export async function getVariables() {
  const { data } = await api.get<VariableEntry[]>('/api/naryad/variables')
  return data
}

export async function getFields() {
  const { data } = await api.get<FieldsResponse>('/api/naryad/fields')
  return data
}

export async function getBindings() {
  const { data } = await api.get<Binding[]>('/api/naryad/bindings')
  return data
}

export async function setBinding(cellRef: string, variableKey: string | null) {
  const { data } = await api.put('/api/naryad/bindings', { cell_ref: cellRef, variable_key: variableKey })
  return data
}

export async function getLabels() {
  const { data } = await api.get<Record<string, string>>('/api/naryad/labels')
  return data
}

export async function setLabel(cellRef: string, text: string) {
  const { data } = await api.put('/api/naryad/labels', { cell_ref: cellRef, text })
  return data
}

export interface GridImage {
  column: number
  row: number
  offsetX: number
  offsetY: number
  width: number
  height: number
  dataUrl: string
}

export interface PreviewResponse {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  grid: Record<string, any>
  images: GridImage[]
}

export async function getPreview(params?: Record<string, any>) {
  const { data } = await api.post<PreviewResponse>('/api/naryad/preview', { params })
  return data
}

export interface KpColumnSpec {
  col: string
  header: string
  desc: string
  var_key: string
}

export async function getKpPreview(params?: Record<string, any>) {
  const { data } = await api.post<PreviewResponse>('/api/kp/preview', { params })
  return data
}

export async function getKpColumns() {
  const { data } = await api.get<{ columns: KpColumnSpec[] }>('/api/kp/columns')
  return data.columns
}

export interface PasportResponse {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  params: Record<string, any>
  designation: string
  designation_base: string
  tu_number: string
  glass_tu_number: string
  full_description: string
  acceptance_text: string
  packaging_text: string
  glass_options: Record<string, string>
  template_filename: string
  is_technical: boolean
}

export async function getPasportDictionaries() {
  const { data } = await api.get<{ glazing_labels: Record<string, string>; technical_door_types: string[] }>(
    '/api/pasport/dictionaries',
  )
  return data
}

export async function getPasportPreview(params?: Record<string, any>) {
  const { data } = await api.post<PasportResponse>('/api/pasport/preview', { params })
  return data
}

// --- API Стеклопакетов ---
export interface StekloCatalog {
  packet_types: string[]
  fire_glasses: string[]
  fire_spacers: string[]
  simple_glass_groups: Record<string, string[]>
  simple_glasses: string[]
  simple_spacers: string[]
  temper_kinds: string[]
  temper_labels: Record<string, string>
  temper_price_options: Record<string, [string, number][]>
  triplex_film_types: Record<string, string>
  triplex_film_default: string
  glass_sheet_mm: [number, number]
  triplex_table_mm: [number, number]
  triplex_roll_mm: number
  facet_eligible_glasses?: string[]
  fire_gels?: Record<string, { id: string; label: string; full_name: string; price: number; factor: number }>
  fire_gel_default?: string
}

export interface StekloRowItem {
  poz?: number
  order_no?: string
  filling: string
  width_mm: number
  height_mm: number
  qty: number
  packet_type?: string
  glasses?: string[]
  spacers?: string[]
  tempers?: string[]
  facets?: boolean[]
  edges?: boolean[]
  temper_prices?: (number | null)[]
  temper_prices2?: (number | null)[]
  film_types?: string[]
  gel_type?: string
  nonstd?: boolean
  markup_pct?: number
  note?: string
  door_id?: number
  position_number?: number
  cost_bd?: any
  cost_unit?: number | null
  cost_sum?: number | null
  cost_price?: number
  price_with_markup?: number | null
  batch_adjusted?: boolean
  batch_delta?: number
}

export interface SheetPlacement {
  x: number
  y: number
  w: number
  h: number
  rotated: boolean
  label: string
  mark: string
  poz: number
}

export interface SheetPacking {
  sheet_index: number
  mark?: string
  mark_sheet_index?: number
  mark_sheets_total?: number
  sheet_w: number
  sheet_h: number
  total_area: number
  used_area: number
  waste_area: number
  efficiency_pct: number
  placements: SheetPlacement[]
}

export interface TriplexBatch {
  batch_index: number
  table_w: number
  table_h: number
  table_1: SheetPlacement[]
  table_1_efficiency: number
  table_2: SheetPlacement[]
  table_2_efficiency: number
  total_items: number
}

export interface CalculateStekloResponse {
  rows: StekloRowItem[]
  cost_total: number
  price_total: number
  total_area_m2: number
  total_qty: number
  sheets_packing: SheetPacking[]
  packing_summary?: {
    total_sheets: number
    total_panes: number
    total_used_area: number
    total_sheet_area: number
    total_waste_area: number
    overall_efficiency_pct: number
    by_mark: {
      mark: string
      sheets: number
      panes: number
      used_area: number
      total_area: number
      efficiency_pct: number
    }[]
  }
  triplex_batches: TriplexBatch[]
  film_summary: {
    roll_width_mm: number
    total_run_m: number
    total_sqm: number
    by_type?: {
      code: string
      label: string
      roll_width_mm: number
      total_run_m: number
      total_sqm: number
    }[]
  }
  missing: { poz: number; filling: string; cost_note: string }[]
  batch_summary?: {
    positions: number
    cost_before: number
    cost_after: number
    savings: number
  } | null
}

export const stekloApi = {
  getCatalog: async () => {
    const { data } = await api.get<StekloCatalog>('/api/steklo/catalog')
    return data
  },
  buildFilling: async (payload: { packet_type: string; glasses: string[]; spacers: string[]; tempers?: string[]; facets?: boolean[]; edges?: boolean[] }) => {
    const { data } = await api.post('/api/steklo/build-filling', payload)
    return data
  },
  calculate: async (rows: StekloRowItem[], markupPct: number = 0, combinedBatch: boolean = false) => {
    const { data } = await api.post<CalculateStekloResponse>('/api/steklo/calculate', {
      rows,
      markup_pct: markupPct,
      combined_batch: combinedBatch,
    })
    return data
  },
  getPendingOrders: async () => {
    const { data } = await api.get('/api/steklo/orders/pending')
    return data
  },
  getHistoryOrders: async () => {
    const { data } = await api.get('/api/steklo/orders/history')
    return data
  },
  createSalesOrder: async (orderNo: string, items: any[], note?: string) => {
    const { data } = await api.post('/api/steklo/orders', { order_no: orderNo, items, note })
    return data
  },
  markOrderImported: async (orderId: number) => {
    const { data } = await api.post(`/api/steklo/orders/${orderId}/import`)
    return data
  },
  extractFromDoorOrder: async (orderId: number) => {
    const { data } = await api.get(`/api/steklo/extract-from-door-order/${orderId}`)
    return data
  },
  getSettings: async () => {
    const { data } = await api.get('/api/steklo/settings')
    return data
  },
  saveSettings: async (overrides: Record<string, any>) => {
    const { data } = await api.post('/api/steklo/settings', { overrides })
    return data
  },
  addCustomCatalogItem: async (kind: 'glasses' | 'frames' | 'films' | 'gels', item: Record<string, any>) => {
    const { data } = await api.post(`/api/steklo/settings/custom/${kind}`, { item })
    return data
  },
  deleteCustomCatalogItem: async (kind: 'glasses' | 'frames' | 'films' | 'gels', itemId: string) => {
    const { data } = await api.delete(`/api/steklo/settings/custom/${kind}/${encodeURIComponent(itemId)}`)
    return data
  },
  downloadReportXlsx: async (rows: StekloRowItem[], markupPct: number = 0, combinedBatch: boolean = false) => {
    const response = await api.post('/api/steklo/export/report-xlsx', {
      rows,
      markup_pct: markupPct,
      combined_batch: combinedBatch,
    }, { responseType: 'blob' })
    return response.data
  },
  downloadMaterialsXlsx: async (rows: StekloRowItem[], markupPct: number = 0) => {
    const response = await api.post('/api/steklo/export/materials-xlsx', { rows, markup_pct: markupPct }, { responseType: 'blob' })
    return response.data
  },
  downloadCostCheckXlsx: async (rows: StekloRowItem[], markupPct: number = 0) => {
    const response = await api.post('/api/steklo/export/cost-check-xlsx', { rows, markup_pct: markupPct }, { responseType: 'blob' })
    return response.data
  },
  downloadWorkOrdersXlsx: async (rows: StekloRowItem[], markupPct: number = 0) => {
    const response = await api.post('/api/steklo/export/work-orders-xlsx', { rows, markup_pct: markupPct }, { responseType: 'blob' })
    return response.data
  },
  downloadKpXlsx: async (
    rows: StekloRowItem[],
    markupPct: number = 0,
    combinedBatch: boolean = false,
    opts?: { kp_number?: string; customer_name?: string; contact_person?: string; manager?: string; notes?: string }
  ) => {
    const response = await api.post('/api/steklo/export/kp-xlsx', {
      rows,
      markup_pct: markupPct,
      combined_batch: combinedBatch,
      ...(opts || {}),
    }, { responseType: 'blob' })
    return response.data
  },
  getReportsHistory: async () => {
    const { data } = await api.get<{ id: number; filename: string; created_at: string; created_by_name: string; exists: boolean }[]>('/api/steklo/reports/history')
    return data
  },
  downloadPastReport: async (docId: number) => {
    const response = await api.get(`/api/steklo/reports/${docId}/download`, { responseType: 'blob' })
    return response.data
  },
  restorePastReport: async (docId: number) => {
    const { data } = await api.post<{ ok: boolean; filename: string; items: StekloRowItem[]; unresolved: any[] }>(`/api/steklo/reports/${docId}/restore`)
    return data
  },
  getOrdersArchive: async (query?: string) => {
    const { data } = await api.get<any[]>('/api/steklo/orders/archive', { params: { query } })
    return data
  },
  updateOrderProdStatus: async (orderId: number, prodStatus: string, notifyBitrix: boolean = true) => {
    const { data } = await api.patch(`/api/steklo/orders/${orderId}/prod-status`, {
      prod_status: prodStatus,
      notify_bitrix: notifyBitrix,
    })
    return data
  },
  batchUpdateOrderProdStatus: async (orderIds: number[], prodStatus: string, notifyBitrix: boolean = true) => {
    const { data } = await api.post('/api/steklo/orders/batch-prod-status', {
      order_ids: orderIds,
      prod_status: prodStatus,
      notify_bitrix: notifyBitrix,
    })
    return data
  },
  getBitrixStatus: async () => {
    const { data } = await api.get<{
      webhook_configured: boolean
      notify_user_id: string
      steklo_spa_entity_type_id: string
      connected: boolean
      user_name: string | null
      error: string | null
    }>('/api/steklo/bitrix-status')
    return data
  },
  syncOrdersFromBitrix: async () => {
    const { data } = await api.post<{
      ok: boolean
      checked: number
      b24_items: number
      updated: number
      linked: number
    }>('/api/steklo/orders/sync-bitrix')
    return data
  },
  mergeSalesOrdersBatch: async (orderIds: number[], batchName: string) => {
    const { data } = await api.post<{
      ok: boolean
      batch_name: string
      items: StekloRowItem[]
      orders_count: number
      items_count: number
    }>('/api/steklo/orders/merge-batch', {
      order_ids: orderIds,
      batch_name: batchName,
    })
    return data
  },
}

export const authApi = {
  getMe: async (timeout?: number) => {
    const { data } = await api.get<User>('/api/auth/me', { timeout })
    return data
  },
  getUsers: async () => {
    const { data } = await api.get<User[]>('/api/auth/users')
    return data
  },
  getCompanyUsers: async () => {
    const { data } = await api.get<User[]>('/api/auth/company-users')
    return data
  },
  setCompanyMembership: async (userId: number, companyCode: string, role: string) => {
    const { data } = await api.put(`/api/auth/users/${userId}/companies/${companyCode}`, { role })
    return data
  },
  revokeCompanyMembership: async (userId: number, companyCode: string) => {
    const { data } = await api.delete(`/api/auth/users/${userId}/companies/${companyCode}`)
    return data
  },
  setCompanyPermission: async (userId: number, companyCode: string, permission: string, allowed: boolean) => {
    const { data } = await api.put(`/api/auth/users/${userId}/companies/${companyCode}/permissions/${encodeURIComponent(permission)}`, { allowed })
    return data
  },
  clearCompanyPermission: async (userId: number, companyCode: string, permission: string) => {
    const { data } = await api.delete(`/api/auth/users/${userId}/companies/${companyCode}/permissions/${encodeURIComponent(permission)}`)
    return data
  },
  getPublicUsers: async () => {
    const { data } = await api.get<User[]>('/api/auth/public-users')
    return data
  },
  getCompanyMembers: async (companyCode: string) => {
    const { data } = await api.get<User[]>(`/api/auth/companies/${companyCode}/users`)
    return data
  },
  createUser: async (payload: { username: string; password: string; full_name: string; role: string; phone?: string; email?: string; company_code?: string }) => {
    const { data } = await api.post('/api/auth/users', payload)
    return data
  },
  changePassword: async (userId: number, newPassword: string) => {
    const { data } = await api.post(`/api/auth/users/${userId}/password`, { new_password: newPassword })
    return data
  },
  deleteUser: async (userId: number) => {
    const { data } = await api.delete(`/api/auth/users/${userId}`)
    return data
  },
  impersonateUser: async (userId: number) => {
    const { data } = await api.post<{ access_token: string; token_type: string; user: User }>(`/api/auth/impersonate/${userId}`)
    return data
  },
  updateUserRole: async (userId: number, role: string) => {
    const { data } = await api.post(`/api/auth/users/${userId}/role`, { role })
    return data
  },
  getPermissions: async () => {
    const { data } = await api.get<Record<string, UserPermissions>>('/api/auth/permissions')
    return data
  },
  savePermissions: async (permissions: Record<string, UserPermissions>) => {
    const { data } = await api.post('/api/auth/permissions', { permissions })
    return data
  },
}

// --- API Цен на двери ---
export interface DoorTypeChoice {
  key: string
  label: string
}

export interface LeafTypeChoice {
  key: string
  label: string
}

export interface DoorPriceItem {
  key: string
  name: string
  price: number
  price_2p?: number
  unit: string
  desc?: string
  is_custom?: boolean
  overridden?: boolean
  name_overridden?: boolean
  door_types?: string[]
  leaf_types?: string[]
  is_applicable?: boolean
  min_w?: number
  max_w?: number
  min_h?: number
  max_h?: number
  max_glass_pct?: number
}

export interface DoorPriceCategory {
  id: string
  title: string
  is_applicable?: boolean
  items: DoorPriceItem[]
}

export interface CustomDoorItem {
  category: string
  key: string
  name: string
  price: number
  unit: string
  description?: string
}

export interface DoorPricesCatalog {
  categories: DoorPriceCategory[]
  custom_items: CustomDoorItem[]
  door_types?: DoorTypeChoice[]
  leaf_types?: LeafTypeChoice[]
  applicable_categories?: string[]
}

export interface EntranceCalculatorSchema {
  can_calculate?: boolean
  can_view_history?: boolean
  can_view_prices?: boolean
  can_manage_prices?: boolean
  door_types: Record<string, string>
  steel_thickness_options: number[]
  leaf_thickness_options_by_type: Record<string, number[]>
  paint_options: Record<string, string>
  fill_types: Record<string, string>
  fill_densities: Record<string, number[]>
  mdf_thickness_options: number[]
  mdf_density_options: Record<string, { label: string; thickness_prices: Record<string, number> }>
  leaf_pattern_options: string[]
  stamp_pattern_options: number[]
  leaf_pattern_labor: { auto_by_type: Record<string, number>; manual: number }
  cnc_milling_options: Record<string, { label: string; price: number }>
  uv_print_patina_price: number
  standard_leaf_sizes: { widths_mm: number[]; height_mm: number }
  outer_panel_mode_options: Record<string, string>
  box_dimension_defaults: Record<string, Record<string, { nalichnik_metal_mm: number; threshold_height_mm: number }>>
  nalichnik_thickness_options: number[]
  nalichnik_default_width_mm: number
  film_options: { value: string; label: string; price: number; roll_width_mm: number }[]
  lock_lengths_by_type: Record<string, string[]>
  lock_brands: Record<string, Record<string, string>>
  handle_options: Record<string, string>
  peephole_options: Record<string, string>
  turn_knob_options: Record<string, string>
  cylinder_options: Record<string, string>
  cylinder_turntable_options: Record<string, string>
  armor_side_options: { value: string; label: string }[]
  hinge_options: Record<string, string>
  hinge_count_options: number[]
  thermo_contour_options: number[]
  weatherstrip_options: Record<string, string>
  bolt_options: Record<string, string>
  opening_side_options: Record<string, string>
  opening_options: Record<string, string>
  box_options: Record<string, string>
  filenka_options: number[]
  filenka_positions_by_count: Record<string, { value: string; label: string; width_mm: number; height_mm: number }[]>
  kovka_options: Record<string, string>
  glazing_price_per_m2: number
  glazing_facet_surcharge: number
  glazing_kovka_surcharge: number
  interior_cladding: Record<string, {
    label: string
    template: string
    type: string
    hint: string
    style: string
    price_share: number
    colors: string[]
    models: { id: string; name: string; price: number | null; variants: { label: string; price: number }[] }[]
  }>
  cladding_mirror: {
    tsarg_price_per_m2: number
    tsarg_lamination_discount: number
    shchit_price_per_m2: number
    edge_options: Record<string, { label: string; price_per_m: number }>
  }
  defaults: Record<string, number | string | boolean | null>
  registry: { key: string; label: string; group: string; unit: string; value: number }[]
  custom_hardware: { id: number; name: string; category: string; price: number; currency: string }[]
}

export interface EntranceCalculationResponse {
  result: {
    blocked?: boolean
    reason?: string
    articles?: Record<string, { sum: number; unit: string }>
    total_cost?: number
    overhead?: number
    total_with_overhead?: number
    margin?: number
    margin_percent?: number
    selling_price?: number
  }
  price_snapshot: Record<string, unknown>
}

export const entranceCalculatorApi = {
  getSchema: async () => {
    const { data } = await api.get<EntranceCalculatorSchema>('/api/calc/entrance/schema')
    return data
  },
  getInteriorModelPhoto: async (series: string, modelId: string) => {
    const { data } = await api.get<Blob>(`/api/calc/entrance/interior-model-photo/${encodeURIComponent(series)}/${encodeURIComponent(modelId)}`, { responseType: 'blob' })
    return data
  },
  calculate: async (params: Record<string, unknown>) => {
    const { data } = await api.post('/api/calc/entrance/calculate', { params })
    return data as EntranceCalculationResponse
  },
  save: async (params: Record<string, unknown>, notes = '') => {
    const { data } = await api.post('/api/calc/entrance/history', { params, notes })
    return data as EntranceCalculationResponse & { id: number }
  },
  getHistory: async () => {
    const { data } = await api.get('/api/calc/entrance/history')
    return data as { id: number; calculation_date: string; door_type: string; width: number; height: number; batch_qty: number; total_cost: number; selling_price: number; notes: string; user_name: string }[]
  },
  getSaved: async (id: number) => {
    const { data } = await api.get(`/api/calc/entrance/history/${id}`)
    return data as { id: number; params: Record<string, any>; result: EntranceCalculationResponse['result']; price_snapshot: Record<string, unknown> }
  },
  getPrices: async () => {
    const { data } = await api.get('/api/calc/entrance/prices')
    return data as { key: string; label: string; group: string; unit: string; value: number; is_override: boolean }[]
  },
  updatePrice: async (key: string, value: number) => {
    const { data } = await api.put('/api/calc/entrance/prices', { value }, { params: { key } })
    return data as { key: string; label: string; group: string; unit: string; value: number; is_override: boolean }
  },
  resetPrice: async (key: string) => {
    const { data } = await api.delete('/api/calc/entrance/prices', { params: { key } })
    return data as { key: string; label: string; group: string; unit: string; value: number; is_override: boolean }
  },
  getPriceHistory: async () => {
    const { data } = await api.get('/api/calc/entrance/prices/history')
    return data as { id: number; key: string; old_value: number | null; new_value: number; changed_at: string; changed_by_name?: string; source: string }[]
  },
}

export const doorPricesApi = {
  getAll: async () => {
    const { data } = await api.get<DoorPricesCatalog>('/api/door-prices')
    return data
  },
  updateCategory: async (
    category: string,
    prices?: Record<string, number>,
    names?: Record<string, string>,
    limits?: Record<string, { min_w?: number; max_w?: number; min_h?: number; max_h?: number; max_glass_pct?: number }>
  ) => {
    const { data } = await api.post('/api/door-prices', { category, prices, names, limits })
    return data
  },
  updateItemLimits: async (item: { category: string; key: string; min_w?: number; max_w?: number; min_h?: number; max_h?: number; max_glass_pct?: number }) => {
    const { data } = await api.post('/api/door-prices/item-limits', item)
    return data
  },
  addItem: async (item: { category: string; name: string; price: number; key?: string; price_2p?: number; unit?: string; desc?: string; door_types?: string[]; leaf_types?: string[]; is_cylinder?: boolean }) => {
    const { data } = await api.post('/api/door-prices/item', item)
    return data
  },
  editItem: async (item: { category: string; key: string; name: string; price: number; price_2p?: number; unit?: string; desc?: string; door_types?: string[]; leaf_types?: string[] }) => {
    const { data } = await api.put('/api/door-prices/item', item)
    return data
  },
  updateItemDoorTypes: async (category: string, key: string, doorTypes: string[]) => {
    const { data } = await api.post('/api/door-prices/item-door-types', { category, key, door_types: doorTypes })
    return data
  },
  updateItemLeafTypes: async (category: string, key: string, leafTypes: string[]) => {
    const { data } = await api.post('/api/door-prices/item-leaf-types', { category, key, leaf_types: leafTypes })
    return data
  },
  deleteItem: async (category: string, key: string) => {
    const { data } = await api.delete(`/api/door-prices/item/${category}/${key}`)
    return data
  },
  moveItem: async (fromCategory: string, toCategory: string, key: string) => {
    const { data } = await api.post('/api/door-prices/move-item', {
      from_category: fromCategory,
      to_category: toCategory,
      key,
    })
    return data
  },
  restoreItem: async (category: string, key: string) => {
    const { data } = await api.post(`/api/door-prices/item/${category}/${key}/restore`)
    return data
  },
  addCustomItem: async (item: { category: string; key: string; name: string; price: number; unit?: string; description?: string }) => {
    const { data } = await api.post('/api/door-prices/custom-item', item)
    return data
  },
  deleteCustomItem: async (key: string) => {
    const { data } = await api.delete(`/api/door-prices/custom-item/${key}`)
    return data
  },
  reset: async () => {
    const { data } = await api.post('/api/door-prices/reset')
    return data
  },
}


