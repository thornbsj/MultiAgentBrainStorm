import MarkdownIt from 'markdown-it'

const md = new MarkdownIt({
  html: false,
  linkify: true,
  breaks: true,
})

export function useMarkdown() {
  function render(content) {
    if (!content) return ''
    return md.render(content)
  }

  return { render }
}
