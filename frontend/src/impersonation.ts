const ADMIN_TOKEN_KEY = 'calc_dev_impersonation_admin_token'
const ADMIN_USER_KEY = 'calc_dev_impersonation_admin_user'
const ADMIN_ROUTE_KEY = 'calc_dev_impersonation_admin_route'

/** Preserve the current platform administrator session before switching to a user. */
export function saveAdminSessionForImpersonation() {
  const token = localStorage.getItem('calc_dev_token')
  const userJson = localStorage.getItem('calc_dev_user')
  if (!token || !userJson) return

  try {
    const user = JSON.parse(userJson)
    if (!user?.platform_admin) return
    // Keep the first admin session if a switch is started more than once.
    if (!sessionStorage.getItem(ADMIN_TOKEN_KEY)) {
      sessionStorage.setItem(ADMIN_TOKEN_KEY, token)
      sessionStorage.setItem(ADMIN_USER_KEY, userJson)
      sessionStorage.setItem(ADMIN_ROUTE_KEY, `${window.location.pathname}${window.location.search}${window.location.hash}`)
    }
  } catch {
    // A malformed user cache must not prevent a role preview from working.
  }
}

export function hasSavedAdminSession() {
  return !!(sessionStorage.getItem(ADMIN_TOKEN_KEY) && sessionStorage.getItem(ADMIN_USER_KEY))
}

export function clearSavedAdminSession() {
  sessionStorage.removeItem(ADMIN_TOKEN_KEY)
  sessionStorage.removeItem(ADMIN_USER_KEY)
  sessionStorage.removeItem(ADMIN_ROUTE_KEY)
}

export function restoreAdminSession() {
  const token = sessionStorage.getItem(ADMIN_TOKEN_KEY)
  const user = sessionStorage.getItem(ADMIN_USER_KEY)
  if (!token || !user) return false

  let route = sessionStorage.getItem(ADMIN_ROUTE_KEY) || '/orders'
  if (!route.startsWith('/')) route = '/orders'
  localStorage.setItem('calc_dev_token', token)
  localStorage.setItem('calc_dev_user', user)
  clearSavedAdminSession()
  window.location.assign(route)
  return true
}
