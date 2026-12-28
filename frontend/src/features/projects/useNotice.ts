import { useState } from 'react'
import { useAnnouncer } from '../../hooks/useAnnouncer'
import type { DetailResult } from '../documents/documentCommon'

export interface Notice {
  result: DetailResult
  show: (message: string) => void
}

/** The outcome line after an action: it takes focus once (see `NoticeLine`) and is announced. */
export function useNotice(): Notice {
  const { announce } = useAnnouncer()
  const [result, setResult] = useState<DetailResult>(null)
  return {
    result,
    show: (message) => {
      setResult({ tone: 'ok', message, focus: true })
      announce(message)
    },
  }
}
