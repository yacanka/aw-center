/** The application supplies the account preference. Public screens use the browser locale. */
let accountLanguage: (() => string | undefined) | undefined

export function registerErrorLanguage(resolve: () => string | undefined) {
  accountLanguage = resolve
  return () => {
    if (accountLanguage === resolve) accountLanguage = undefined
  }
}

export function usesTurkishErrors(): boolean {
  const language = accountLanguage?.() ?? globalThis.window?.navigator?.language ?? 'en'
  return /^tr(?:-|$)/i.test(language)
}

export function errorText(english: string, turkish: string): string {
  return usesTurkishErrors() ? turkish : english
}
