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
const pageHost = window.location.hostname
export const API_BASE = `http://${pageHost === 'localhost' ? '127.0.0.1' : pageHost}:8010`

export const api = axios.create({ baseURL: API_BASE })

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('calc_dev_token')
  if (token) {
    config.headers = config.headers ?? {}
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

export interface User {
  id: number
  username: string
  full_name: string
  role: string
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

