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
// При открытии через порт 8010 используем относительный путь '' — это защищает от проблем с IP/VPN
export const API_BASE = window.location.port === '8010' ? '' : `http://${targetHost}:8010`

export const api = axios.create({ baseURL: API_BASE })

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('calc_dev_token')
  if (token) {
    config.headers = config.headers ?? {}
    config.headers.Authorization = `Bearer ${token}`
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

export interface User {
  id: number
  username: string
  full_name: string
  role: string
  permissions?: UserPermissions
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
  temper_prices?: (number | null)[]
  temper_prices2?: (number | null)[]
  film_types?: string[]
  nonstd?: boolean
  markup_pct?: number
  note?: string
  door_id?: number
  position_number?: number
  cost_bd?: any
  cost_price?: number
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
  triplex_batches: TriplexBatch[]
  film_summary: {
    roll_width_mm: number
    total_run_m: number
    total_sqm: number
  }
  missing: { poz: number; filling: string; cost_note: string }[]
}

export const stekloApi = {
  getCatalog: async () => {
    const { data } = await api.get<StekloCatalog>('/api/steklo/catalog')
    return data
  },
  buildFilling: async (payload: { packet_type: string; glasses: string[]; spacers: string[]; tempers?: string[] }) => {
    const { data } = await api.post('/api/steklo/build-filling', payload)
    return data
  },
  calculate: async (rows: StekloRowItem[], markupPct: number = 0) => {
    const { data } = await api.post<CalculateStekloResponse>('/api/steklo/calculate', { rows, markup_pct: markupPct })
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
  downloadReportXlsx: async (rows: StekloRowItem[], markupPct: number = 0) => {
    const response = await api.post('/api/steklo/export/report-xlsx', { rows, markup_pct: markupPct }, { responseType: 'blob' })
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
  getReportsHistory: async () => {
    const { data } = await api.get<{ id: number; filename: string; file_path: string; created_at: string; created_by_name: string; exists: boolean }[]>('/api/steklo/reports/history')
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
  getMe: async () => {
    const { data } = await api.get<User>('/api/auth/me')
    return data
  },
  getUsers: async () => {
    const { data } = await api.get<User[]>('/api/auth/users')
    return data
  },
  getPublicUsers: async () => {
    const { data } = await api.get<User[]>('/api/auth/public-users')
    return data
  },
  createUser: async (payload: { username: string; password: string; full_name: string; role: string; phone?: string; email?: string }) => {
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
export interface DoorPriceItem {
  key: string
  name: string
  price: number
  unit: string
  desc?: string
  overridden?: boolean
}

export interface DoorPriceCategory {
  id: string
  title: string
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
}

export const doorPricesApi = {
  getAll: async () => {
    const { data } = await api.get<DoorPricesCatalog>('/api/door-prices')
    return data
  },
  updateCategory: async (category: string, prices: Record<string, number>) => {
    const { data } = await api.post('/api/door-prices', { category, prices })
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


