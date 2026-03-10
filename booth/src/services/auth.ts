import { createAuth0Client, type Auth0Client, type User } from '@auth0/auth0-spa-js'
import { reactive } from 'vue'
import type { AuthConfig } from '../types'

const DEFAULT_REDIRECT_CALLBACK = () => {
  window.history.replaceState({}, document.title, window.location.pathname)
}

interface AuthState {
  loading: boolean
  isAuthenticated: boolean
  user: User | null
  popupOpen: boolean
  error: unknown
}

const state = reactive<AuthState>({
  loading: true,
  isAuthenticated: false,
  user: null,
  popupOpen: false,
  error: null,
})

let auth0Client: Auth0Client | null = null
let initPromise: Promise<void> | null = null

export function useAuthState(): AuthState {
  return state
}

export async function initAuth(): Promise<void> {
  if (initPromise !== null) {
    return initPromise
  }

  initPromise = (async () => {
    const response = await fetch('./auth-config.json')
    const authConfig = (await response.json()) as AuthConfig

    const client = await createAuth0Client({
      domain: authConfig.domain,
      clientId: authConfig.clientId,
      authorizationParams: {
        audience: authConfig.audience,
        redirect_uri: /^([^#]*)/.exec(window.location.href)?.[1] ?? window.location.origin,
      },
    })
    auth0Client = client

    try {
      if (window.location.search.includes('code=') && window.location.search.includes('state=')) {
        await client.handleRedirectCallback()
        DEFAULT_REDIRECT_CALLBACK()
      }
    } catch (error) {
      state.error = error
    } finally {
      state.isAuthenticated = await client.isAuthenticated()
      state.user = state.isAuthenticated ? (await client.getUser()) ?? null : null
      state.loading = false
    }
  })()

  return initPromise
}

function getClient(): Auth0Client {
  if (auth0Client === null) {
    throw new Error('Auth has not been initialized yet.')
  }

  return auth0Client
}

export function loginWithRedirect(): Promise<void> {
  return getClient().loginWithRedirect()
}

export function getTokenSilently(): Promise<string> {
  return getClient().getTokenSilently()
}

export function logout(): Promise<void> {
  return getClient().logout({
    logoutParams: {
      returnTo: window.location.origin,
    },
  })
}
