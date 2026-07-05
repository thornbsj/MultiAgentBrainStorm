const LEVELS = { debug: 0, info: 1, warn: 2, error: 3 }

const envLevel = LEVELS[import.meta.env.VITE_LOG_LEVEL] ?? (import.meta.env.DEV ? LEVELS.debug : LEVELS.warn)

export function createLogger(tag) {
  const prefix = tag ? `[${tag}]` : ''
  return {
    debug: (...args) => envLevel <= LEVELS.debug && console.debug(prefix, ...args),
    info: (...args) => envLevel <= LEVELS.info && console.info(prefix, ...args),
    warn: (...args) => envLevel <= LEVELS.warn && console.warn(prefix, ...args),
    error: (...args) => envLevel <= LEVELS.error && console.error(prefix, ...args),
  }
}

export default createLogger('')
