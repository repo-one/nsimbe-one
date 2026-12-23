import { createContext, useContext, useEffect } from 'react'

export interface Announcer {
  announce: (message: string) => void
}

export const AnnouncerContext = createContext<Announcer>({ announce: () => undefined })

export function useAnnouncer(): Announcer {
  return useContext(AnnouncerContext)
}

/** Announces `message` politely through the shell's live region whenever it changes. */
export function useAnnouncement(message: string | null): void {
  const { announce } = useAnnouncer()
  useEffect(() => {
    if (message) announce(message)
  }, [message, announce])
}
