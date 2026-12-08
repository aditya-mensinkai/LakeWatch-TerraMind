/// <reference types="vite/client" />

declare module 'virtual:inline-data' {
  const map: Record<string, unknown>
  export default map
}

/** Vite asset imports resolved to a URL string */
declare module '*?url' {
  const url: string
  export default url
}
