/**
 * 头像缓存破坏工具
 * 通过在 URL 追加版本号查询参数，使浏览器在页面刷新时重新请求头像文件，
 * 避免因浏览器启发式缓存导致更新头像后页面仍显示旧图。
 * 版本号在页面加载时生成一次，同一页面生命周期内保持一致。
 */
const avatarVersion = Date.now()

export function useAvatarCache() {
  /**
   * 为头像 URL 追加缓存破坏参数
   * @param {string|undefined|null} url 原始头像 URL
   * @returns {string} 带版本号查询参数的 URL，若入参为空则返回空字符串
   */
  function avatarUrl(url) {
    if (!url) return ''
    const separator = url.includes('?') ? '&' : '?'
    return `${url}${separator}v=${avatarVersion}`
  }

  return { avatarUrl }
}
