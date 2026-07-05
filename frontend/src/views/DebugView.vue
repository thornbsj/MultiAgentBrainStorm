<template>
  <div class="debug-view">
    <!-- 顶栏 -->
    <div class="debug-toolbar">
      <div class="toolbar-left">
        <h2 class="title">LLM 调用实时日志</h2>
        <span class="count">共 {{ filtered.length }} / {{ debugStore.llmCalls.length }} 条</span>
      </div>

      <div class="toolbar-filters">
        <label class="filter-check cache-toggle" :title="debugStore.explicitCacheEnabled ? '显式缓存已开启：稳定前缀内容会被缓存，命中时 Token 费用降 90%' : '显式缓存已关闭'">
          <input type="checkbox" v-model="debugStore.explicitCacheEnabled" />
          显式缓存
        </label>
        <span v-if="debugStore.totalCachedTokens > 0" class="cache-stats" title="缓存命中 Token 累计">
          cache: {{ formatNumber(debugStore.totalCachedTokens) }}
        </span>
        <input
          v-model="filterKeyword"
          class="filter-input"
          placeholder="关键字搜索（caller / 内容 / 响应）"
        />
        <select v-model="filterCaller" class="filter-select">
          <option value="">全部调用源</option>
          <option v-for="c in callerOptions" :key="c" :value="c">{{ c }}</option>
        </select>
        <label class="filter-check">
          <input type="checkbox" v-model="onlyErrors" />
          仅错误
        </label>
        <button class="btn btn-ghost" @click="toggleAll">
          {{ allExpanded ? '全部折叠' : '全部展开' }}
        </button>
        <button class="btn btn-danger" @click="debugStore.clearCalls()">清空</button>
      </div>
    </div>

    <!-- 暂停提示 -->
    <div v-if="debugStore.waitingStep" class="pause-banner">
      调试已暂停于 <strong>{{ debugStore.currentPauseLabel }}</strong>
      <span v-if="debugStore.currentPausePhase"> · 阶段：{{ debugStore.currentPausePhase }}</span>
      ，请返回主页点击「下一步」继续。
    </div>

    <!-- LLM 调用列表 -->
    <div class="call-list" v-if="filtered.length">
      <div
        v-for="(call, idx) in filtered"
        :key="call._id || idx"
        class="call-card"
        :class="{ 'has-error': !!call.error }"
      >
        <div class="call-header" @click="toggle(call._id)">
          <span class="caret">{{ isExpanded(call._id) ? '▾' : '▸' }}</span>
          <span class="caller">{{ call.caller || '(unknown)' }}</span>
          <span class="time">{{ formatTime(call.timestamp) }}</span>
          <span class="elapsed">{{ call.elapsed_ms }}ms</span>
          <span class="tokens" v-if="call.token_usage">
            tokens: {{ call.token_usage.total_tokens || (call.token_usage.input_tokens + call.token_usage.output_tokens) || '-' }}
          </span>
          <span class="cache-hit" v-if="call.cache_info && call.cache_info.cached_tokens">
            cache: +{{ formatNumber(call.cache_info.cached_tokens) }}
          </span>
          <span class="tool-calls" v-if="call.tool_calls_count">
            tool_calls: {{ call.tool_calls_count }}
          </span>
          <span class="status" :class="{ ok: !call.error, err: !!call.error }">
            {{ call.error ? '失败' : '成功' }}
          </span>
        </div>

        <div v-if="isExpanded(call._id)" class="call-body">
          <!-- 调用参数 -->
          <div class="section">
            <div class="section-title">调用参数</div>
            <div class="kv-grid">
              <div><label>model</label><span>{{ call.model || '-' }}</span></div>
              <div><label>temperature</label><span>{{ call.params?.temperature ?? '-' }}</span></div>
              <div><label>top_p</label><span>{{ call.params?.top_p ?? '-' }}</span></div>
              <div><label>request_id</label><span>{{ call.request_id || '-' }}</span></div>
              <div><label>messages_count</label><span>{{ call.messages_count ?? '-' }}</span></div>
              <div><label>response_length</label><span>{{ call.response_length ?? '-' }}</span></div>
              <div><label>cached_tokens</label><span>{{ call.cache_info?.cached_tokens || 0 }}</span></div>
              <div><label>cache_creation</label><span>{{ call.cache_info?.cache_creation_input_tokens || 0 }}</span></div>
            </div>
          </div>

          <!-- 输入 messages -->
          <div class="section">
            <div class="section-title">输入 Messages（{{ (call.messages_summary || []).length }}）</div>
            <div
              v-for="(m, i) in (call.messages_summary || [])"
              :key="i"
              class="msg-block"
              :class="'role-' + (m.role || 'unknown')"
            >
              <div class="msg-role">{{ m.role }}</div>
              <pre class="msg-content">{{ formatContent(m.content) }}</pre>
              <div v-if="m.tool_calls && m.tool_calls.length" class="tool-calls-block">
                <div class="sub-title">tool_calls</div>
                <pre>{{ JSON.stringify(m.tool_calls, null, 2) }}</pre>
              </div>
            </div>
          </div>

          <!-- 响应 -->
          <div class="section">
            <div class="section-title">响应内容</div>
            <pre class="response">{{ call.response || '(空响应)' }}</pre>
          </div>

          <!-- 错误 -->
          <div v-if="call.error" class="section">
            <div class="section-title error-title">错误</div>
            <pre class="error-block">{{ call.error }}</pre>
          </div>
        </div>
      </div>
    </div>

    <div v-else class="empty-state">
      <div class="empty-icon">📭</div>
      <div class="empty-text">暂无 LLM 调用记录</div>
      <div class="empty-sub">开启调试模式并启动会话后，此处会实时显示每次 LLM 调用的输入与输出。</div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'
import { useDebugStore } from '../stores/debug.js'

const debugStore = useDebugStore()

const filterKeyword = ref('')
const filterCaller = ref('')
const onlyErrors = ref(false)
const expandedSet = ref(new Set())
const allExpanded = ref(false)

const callerOptions = computed(() => {
  const s = new Set()
  debugStore.llmCalls.forEach(c => { if (c.caller) s.add(c.caller) })
  return Array.from(s).sort()
})

const filtered = computed(() => {
  const kw = filterKeyword.value.trim().toLowerCase()
  return debugStore.llmCalls.filter(c => {
    if (onlyErrors.value && !c.error) return false
    if (filterCaller.value && c.caller !== filterCaller.value) return false
    if (!kw) return true
    const hay = [
      c.caller || '',
      c.response || '',
      c.error || '',
      JSON.stringify(c.messages_summary || '')
    ].join('\n').toLowerCase()
    return hay.includes(kw)
  })
})

function isExpanded(id) {
  if (allExpanded.value) return true
  return expandedSet.value.has(id)
}

function toggle(id) {
  if (!id) return
  if (allExpanded.value) {
    // 展开所有时切换单个 → 先把所有 id 填充，再移除此 id
    const all = new Set(debugStore.llmCalls.map(c => c._id))
    all.delete(id)
    expandedSet.value = all
    allExpanded.value = false
    return
  }
  const next = new Set(expandedSet.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  expandedSet.value = next
}

function toggleAll() {
  allExpanded.value = !allExpanded.value
  expandedSet.value = new Set()
}

function formatTime(ts) {
  if (!ts) return '-'
  try {
    const d = new Date(ts)
    return d.toLocaleTimeString('zh-CN', { hour12: false }) + '.' + String(d.getMilliseconds()).padStart(3, '0')
  } catch {
    return ts
  }
}

function formatContent(c) {
  if (c == null) return '(空)'
  if (typeof c === 'string') return c
  try { return JSON.stringify(c, null, 2) } catch { return String(c) }
}

function formatNumber(num) {
  if (num >= 1000000) return (num / 1000000).toFixed(1) + 'M'
  if (num >= 1000) return (num / 1000).toFixed(1) + 'K'
  return num.toString()
}
</script>

<style scoped>
.debug-view {
  height: calc(100vh - 52px);
  overflow: auto;
  background: #ffffff;
  color: #1a202c;
  padding: 16px 20px 40px;
  font-size: 13px;
}

.debug-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  padding: 10px 14px;
  background: #f0f2f5;
  border: 1px solid #e2e6ec;
  border-radius: 8px;
  position: sticky;
  top: 0;
  z-index: 10;
}
.toolbar-left {
  display: flex;
  align-items: baseline;
  gap: 10px;
}
.title {
  font-size: 15px;
  margin: 0;
  color: #111827;
  font-weight: 600;
}
.count { font-size: 12px; color: #8896ab; }

.toolbar-filters {
  margin-left: auto;
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
}
.filter-input, .filter-select {
  background: #ffffff;
  border: 1px solid #e2e6ec;
  color: #1a202c;
  padding: 5px 8px;
  border-radius: 4px;
  font-size: 12px;
  outline: none;
}
.filter-input { width: 220px; }
.filter-check {
  display: flex; align-items: center; gap: 4px;
  font-size: 12px; color: #5a6577;
  cursor: pointer;
}
.filter-check input { accent-color: #faad14; }

.cache-toggle { font-weight: 500; color: #1a202c; }
.cache-toggle input { accent-color: #52c41a; }
.cache-stats {
  font-size: 11px;
  color: #52c41a;
  font-weight: 600;
  padding: 2px 6px;
  background: #edf7ee;
  border-radius: 3px;
}
.cache-hit {
  color: #52c41a;
  font-weight: 500;
}

.btn {
  padding: 5px 12px;
  border-radius: 4px;
  border: 1px solid #e2e6ec;
  background: #e5e7eb;
  color: #1a202c;
  font-size: 12px;
  cursor: pointer;
  transition: all 0.2s;
}
.btn:hover { background: #e2e6ec; }
.btn-ghost { background: transparent; }
.btn-danger { background: #fee2e2; color: #dc2626; border-color: #fca5a5; }
.btn-danger:hover { background: #fca5a5; }

.pause-banner {
  margin-top: 12px;
  padding: 10px 14px;
  background: #fef3cd;
  border: 1px solid #fcd34d;
  border-radius: 6px;
  color: #b45309;
  font-size: 13px;
}

.call-list {
  margin-top: 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.call-card {
  background: #f0f2f5;
  border: 1px solid #e2e6ec;
  border-radius: 6px;
  overflow: hidden;
}
.call-card.has-error { border-color: #fca5a5; }

.call-header {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px 12px;
  cursor: pointer;
  user-select: none;
  font-size: 12px;
}
.call-header:hover { background: #e5e7eb; }
.caret { width: 12px; color: #8896ab; }
.caller { color: #4f9cf9; font-weight: 600; flex-shrink: 0; }
.time { color: #5a6577; font-family: monospace; }
.elapsed { color: #b45309; }
.tokens { color: #52c41a; }
.tool-calls { color: #b37feb; }
.status { margin-left: auto; padding: 1px 8px; border-radius: 3px; font-size: 11px; }
.status.ok { background: #edf7ee; color: #52c41a; }
.status.err { background: #fee2e2; color: #dc2626; }

.call-body {
  padding: 12px 14px;
  border-top: 1px solid #e2e6ec;
  background: #ffffff;
}
.section { margin-bottom: 14px; }
.section-title {
  font-size: 12px;
  color: #5a6577;
  font-weight: 600;
  margin-bottom: 6px;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}
.error-title { color: #dc2626; }

.kv-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 6px 16px;
  font-size: 12px;
}
.kv-grid label {
  color: #8896ab;
  margin-right: 6px;
  display: inline-block;
  min-width: 110px;
}
.kv-grid span { color: #1a202c; font-family: monospace; }

.msg-block {
  margin: 6px 0;
  border-left: 3px solid #e2e6ec;
  padding: 6px 10px;
  background: #f7f8fa;
  border-radius: 0 4px 4px 0;
}
.msg-block.role-system { border-left-color: #4f9cf9; }
.msg-block.role-user { border-left-color: #52c41a; }
.msg-block.role-assistant { border-left-color: #faad14; }
.msg-block.role-tool { border-left-color: #b37feb; }

.msg-role {
  font-size: 11px;
  font-weight: 600;
  color: #5a6577;
  text-transform: uppercase;
  letter-spacing: 0.8px;
  margin-bottom: 4px;
}
.msg-content {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: 'Consolas', 'Courier New', monospace;
  font-size: 12px;
  color: #1a202c;
  max-height: 400px;
  overflow: auto;
  background: transparent;
}

.tool-calls-block { margin-top: 6px; }
.sub-title { font-size: 11px; color: #8896ab; margin-bottom: 3px; }
.tool-calls-block pre {
  background: #f8f9fb;
  padding: 6px 8px;
  border-radius: 3px;
  font-size: 11px;
  max-height: 200px;
  overflow: auto;
  color: #b37feb;
}

.response {
  margin: 0;
  padding: 8px 10px;
  background: #f7f8fa;
  border-left: 3px solid #52c41a;
  border-radius: 0 4px 4px 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: 'Consolas', 'Courier New', monospace;
  font-size: 12px;
  color: #111827;
  max-height: 500px;
  overflow: auto;
}

.error-block {
  margin: 0;
  padding: 8px 10px;
  background: #fde8e8;
  border-left: 3px solid #dc2626;
  border-radius: 0 4px 4px 0;
  color: #dc2626;
  font-size: 12px;
  white-space: pre-wrap;
}

.empty-state {
  margin-top: 60px;
  text-align: center;
  color: #8896ab;
}
.empty-icon { font-size: 42px; margin-bottom: 8px; }
.empty-text { font-size: 15px; margin-bottom: 6px; color: #5a6577; }
.empty-sub { font-size: 12px; max-width: 480px; margin: 0 auto; }
</style>
