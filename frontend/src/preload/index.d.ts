import type { EvaApi } from './index'

declare global {
  interface Window {
    eva?: EvaApi
  }
}

export {}
