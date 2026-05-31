<template>
  <div class="bubble" :class="[bubbleClass, isSystem && 'bubble-system', isError && 'bubble-error']">
    <!-- 主持人决策气泡 -->
    <template v-if="isHostDecision">
      <div class="bubble-header">
        <div class="bubble-avatar">
          <div class="avatar-host">🎯</div>
        </div>
        <div class="bubble-meta">
          <span class="bubble-agent-name">主持人决策</span>
          <span class="decision-action-badge" :class="decisionActionClass">
            {{ decisionActionLabel }}
          </span>
        </div>
        <span class="bubble-time">{{ formatTime(timestamp) }}</span>
      </div>
      <div class="bubble-body host-decision-body">
        <div class="decision-reason">{{ content }}</div>
        <div v-if="bubble.action === 'continue' && bubble.continue_agents?.length" class="decision-next-speakers">
          <span class="next-speakers-label">下一轮优先发言：</span>
          <span v-for="speaker in bubble.continue_agents" :key="speaker" class="speaker-tag">{{ speaker }}</span>
        </div>
      </div>
    </template>

    <!-- 主持人提炼中气泡 -->
    <template v-else-if="isHostExtracting">
      <div class="bubble-host-extracting">
        <div class="bubble-avatar">
          <div class="avatar-host">🧠</div>
        </div>
        <span class="extracting-text">{{ content }}</span>
        <div class="loading-dots">
          <span></span><span></span><span></span>
        </div>
      </div>
    </template>

    <!-- 主持人提炼完成气泡 -->
    <template v-else-if="isHostExtractDone">
      <div class="bubble-host-extract-done">
        <span class="extract-done-icon">✅</span>
        <span>{{ content }}</span>
      </div>
    </template>

    <!-- 投票结果气泡 -->
    <template v-else-if="isVoteResult">
      <div class="bubble-header">
        <div class="bubble-avatar">
          <div class="avatar-vote-result">🗳️</div>
        </div>
        <div class="bubble-meta">
          <span class="bubble-agent-name">投票汇总</span>
        </div>
        <span class="bubble-time">{{ formatTime(timestamp) }}</span>
      </div>
      <div class="bubble-body vote-result-body">
        <div v-if="content" class="vote-summary-text">{{ content }}</div>
        <div v-if="bubble.votes_summary" class="vote-bars">
          <div v-for="(count, label) in bubble.votes_summary" :key="label" class="vote-bar-item">
            <span class="vote-bar-label">{{ voteLabel(label) }}</span>
            <div class="vote-bar-track">
              <div class="vote-bar-fill" :class="'vote-fill-' + label" :style="{ width: votePercent(count) + '%' }"></div>
            </div>
            <span class="vote-bar-count">{{ count }}</span>
          </div>
        </div>
      </div>
    </template>

    <!-- Agent气泡 -->
    <template v-else-if="!isSystem && !isError">
      <div class="bubble-header">
        <div class="bubble-avatar">
          <img v-if="avatar" :src="avatarUrl(avatar)" :alt="agentName" @error="onAvatarError" />
          <div v-else class="avatar-default">{{ agentName?.charAt(0) }}</div>
        </div>
        <div class="bubble-meta">
          <span class="bubble-agent-name">{{ agentName }}</span>
          <span class="bubble-badge" :class="`badge-${action}`">
            {{ actionLabel }}
          </span>
          <span class="bubble-round">R{{ round }}</span>
        </div>
        <span class="bubble-time">{{ formatTime(timestamp) }}</span>
      </div>
      
      <!-- Thinking 部分（可折叠，默认折叠） -->
      <details v-if="thinking && thinking.trim()" class="thinking-section">
        <summary class="thinking-toggle">
          <span class="thinking-icon">💭</span>
          <span class="thinking-label">思考过程</span>
          <span class="thinking-arrow">▼</span>
        </summary>
        <div class="thinking-content markdown-content" v-html="render(thinking)"></div>
      </details>
      
      <!-- Answer 部分 -->
      <div class="bubble-body markdown-content" v-html="render(content)"></div>
    </template>

    <!-- 系统消息 -->
    <template v-else>
      <div class="system-content">{{ content }}</div>
    </template>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useMarkdown } from '../composables/useMarkdown.js'
import { useAvatarCache } from '../composables/useAvatarCache.js'

const props = defineProps({
  action: { type: String, default: 'speak' },
  agentName: String,
  avatar: String,
  content: String,
  thinking: String,  // 新增 thinking 字段
  round: Number,
  timestamp: String,
  type: { type: String, default: 'agent' },
  bubble: { type: Object, default: () => ({}) }
})

const { render } = useMarkdown()
const { avatarUrl } = useAvatarCache()

const isSystem = computed(() => props.type === 'system')
const isError = computed(() => props.type === 'error')
const isHostDecision = computed(() => props.type === 'host_decision')
const isHostExtracting = computed(() => props.type === 'host_extracting')
const isHostExtractDone = computed(() => props.type === 'host_extract_done')
const isVoteResult = computed(() => props.type === 'vote_result')

const bubbleClass = computed(() => {
  if (isHostDecision.value) return 'bubble-host-decision'
  if (isHostExtracting.value) return 'bubble-host-extracting-wrap'
  if (isHostExtractDone.value) return 'bubble-host-extract-done-wrap'
  if (isVoteResult.value) return 'bubble-vote-result'
  return `bubble-${props.action}`
})

const actionLabel = computed(() => ({
  speak: '💬 发言',
  think: '🧠 思考',
  vote: '🗳️ 投票'
}[props.action] || props.action))

const decisionActionClass = computed(() => {
  const act = props.bubble?.action || props.action
  return act === 'continue' ? 'decision-continue' : 'decision-stop'
})

const decisionActionLabel = computed(() => {
  const act = props.bubble?.action || props.action
  return act === 'continue' ? '继续' : '停止'
})

// 投票结果辅助
const totalVotes = computed(() => {
  const summary = props.bubble?.votes_summary
  if (!summary) return 0
  return Object.values(summary).reduce((s, v) => s + v, 0)
})

function votePercent(count) {
  if (totalVotes.value === 0) return 0
  return Math.round((count / totalVotes.value) * 100)
}

function voteLabel(key) {
  const map = { adopt: '采纳', accept: '采纳', pending: '待定', reject: '拒绝', approve: '赞成', oppose: '反对', abstain: '弃权' }
  return map[key] || key
}

function onAvatarError(e) {
  e.target.style.display = 'none'
}

function formatTime(ts) {
  if (!ts) return ''
  try {
    return new Date(ts).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
  } catch { return '' }
}
</script>

<style scoped>
.bubble {
  padding: 12px 16px;
  border-radius: 10px;
  margin-bottom: 8px;
  border-left: 4px solid transparent;
  transition: background 0.15s;
}
.bubble-speak {
  background: #e8f0fe;
  border-left-color: #4f9cf9;
}
.bubble-think {
  background: #f0edf8;
  border-left-color: #6c5ce7;
  opacity: 0.85;
}
.bubble-vote {
  background: #fef3cd;
  border-left-color: #fa8c16;
}
.bubble-system {
  background: #edf7ee;
  border-left-color: #52c41a;
  padding: 8px 16px;
}
.bubble-error {
  background: #fde8e8;
  border-left-color: #ff4d4f;
  padding: 8px 16px;
}

/* 主持人决策气泡 */
.bubble-host-decision {
  background: #fdf2e9;
  border-left-color: #fadb14;
  border-image: linear-gradient(to bottom, #fadb14, #d4a017) 1;
}

/* 投票结果气泡 */
.bubble-vote-result {
  background: #e8f0fe;
  border-left-color: #69c0ff;
}

.bubble-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
.bubble-avatar {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  overflow: hidden;
  flex-shrink: 0;
}
.bubble-avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.avatar-default {
  width: 28px;
  height: 28px;
  background: linear-gradient(135deg, #4f9cf9, #6c5ce7);
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  font-weight: 700;
  color: white;
}
.avatar-host {
  width: 28px;
  height: 28px;
  background: linear-gradient(135deg, #fadb14, #d4a017);
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 14px;
}
.avatar-vote-result {
  width: 28px;
  height: 28px;
  background: linear-gradient(135deg, #69c0ff, #4f9cf9);
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 14px;
}

.bubble-meta { display: flex; align-items: center; gap: 6px; flex: 1; }
.bubble-agent-name { font-size: 13px; font-weight: 600; color: #2d3748; }
.bubble-badge {
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 4px;
  font-weight: 500;
}
.badge-speak { background: #dbeafe; color: #4f9cf9; }
.badge-think { background: #ede9fe; color: #7c3aed; }
.badge-vote  { background: #fef3cd; color: #fa8c16; }

/* 主持人决策标签 */
.decision-action-badge {
  font-size: 11px;
  padding: 1px 8px;
  border-radius: 4px;
  font-weight: 600;
}
.decision-continue { background: #edf7ee; color: #52c41a; }
.decision-stop { background: #fde8e8; color: #ff4d4f; }

.bubble-round { font-size: 11px; color: #9ca3af; }
.bubble-time { font-size: 11px; color: #9ca3af; margin-left: auto; }

.bubble-body {
  font-size: 14px;
  line-height: 1.6;
  color: #374151;
  word-break: break-word;
  padding-left: 36px;
}

/* 主持人决策内容 */
.host-decision-body .decision-reason {
  margin-bottom: 8px;
}
.decision-next-speakers {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 6px;
}
.next-speakers-label {
  font-size: 12px;
  color: #5a6577;
}
.speaker-tag {
  font-size: 11px;
  padding: 2px 8px;
  background: #e5e7eb;
  border-radius: 10px;
  color: #2563eb;
}

/* 投票结果内容 */
.vote-summary-text {
  margin-bottom: 10px;
  font-size: 13px;
  color: #5a6577;
}
.vote-bars {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.vote-bar-item {
  display: flex;
  align-items: center;
  gap: 8px;
}
.vote-bar-label {
  font-size: 12px;
  color: #5a6577;
  width: 36px;
  text-align: right;
  flex-shrink: 0;
}
.vote-bar-track {
  flex: 1;
  height: 8px;
  background: #edf0f4;
  border-radius: 4px;
  overflow: hidden;
}
.vote-bar-fill {
  height: 100%;
  border-radius: 4px;
  transition: width 0.3s ease;
}
.vote-fill-adopt, .vote-fill-accept, .vote-fill-approve { background: #52c41a; }
.vote-fill-pending, .vote-fill-abstain { background: #fa8c16; }
.vote-fill-reject, .vote-fill-oppose { background: #ff4d4f; }
.vote-bar-count {
  font-size: 12px;
  color: #8896ab;
  width: 24px;
  flex-shrink: 0;
}

.system-content { font-size: 13px; color: #6ab04c; }
.bubble-error .system-content { color: #ff7875; }

/* Thinking 部分样式（仿 Deepseek） */
.thinking-section {
  margin: 8px 0 8px 36px;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #f5f7fa;
  overflow: hidden;
}

.thinking-toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 8px 12px;
  cursor: pointer;
  font-size: 12px;
  color: #8896ab;
  background: #eef1f5;
  user-select: none;
  transition: background 0.2s;
  list-style: none;
}

.thinking-toggle::-webkit-details-marker {
  display: none;
}

.thinking-toggle:hover {
  background: #e2e6ec;
}

.thinking-icon {
  font-size: 14px;
}

.thinking-label {
  font-weight: 500;
}

.thinking-arrow {
  margin-left: auto;
  font-size: 10px;
  transition: transform 0.2s;
}

.thinking-section[open] .thinking-arrow {
  transform: rotate(180deg);
}

.thinking-content {
  padding: 12px;
  font-size: 13px;
  line-height: 1.6;
  color: #8896ab;
  border-top: 1px solid #edf0f4;
  font-style: italic;
}

/* Markdown内容样式 */
.markdown-content {
  word-break: break-word;
}
.markdown-content :deep(h1),
.markdown-content :deep(h2),
.markdown-content :deep(h3),
.markdown-content :deep(h4),
.markdown-content :deep(h5),
.markdown-content :deep(h6) {
  margin: 12px 0 6px;
  font-weight: 600;
  color: #1a202c;
}
.markdown-content :deep(h1) { font-size: 18px; }
.markdown-content :deep(h2) { font-size: 16px; }
.markdown-content :deep(h3) { font-size: 15px; }

.markdown-content :deep(p) {
  margin: 6px 0;
}
.markdown-content :deep(ul),
.markdown-content :deep(ol) {
  padding-left: 20px;
  margin: 6px 0;
}
.markdown-content :deep(li) {
  margin: 3px 0;
  color: #374151;
}
.markdown-content :deep(code) {
  background: #edf0f4;
  padding: 2px 6px;
  border-radius: 4px;
  font-size: 13px;
  font-family: 'Consolas', 'Monaco', monospace;
  color: #1a202c;
}
.markdown-content :deep(pre) {
  background: #edf0f4;
  padding: 12px;
  border-radius: 6px;
  overflow-x: auto;
  margin: 8px 0;
}
.markdown-content :deep(pre code) {
  background: none;
  padding: 0;
  font-size: 12px;
}
.markdown-content :deep(blockquote) {
  border-left: 3px solid #c9cdd6;
  padding-left: 12px;
  margin: 8px 0;
  color: #8896ab;
  font-style: italic;
}
.markdown-content :deep(table) {
  border-collapse: collapse;
  width: 100%;
  margin: 8px 0;
  font-size: 13px;
}
.markdown-content :deep(th),
.markdown-content :deep(td) {
  border: 1px solid #e2e6ec;
  padding: 6px 10px;
  text-align: left;
}
.markdown-content :deep(th) {
  background: #edf0f4;
  font-weight: 600;
  color: #1a202c;
}
.markdown-content :deep(a) {
  color: #4f9cf9;
  text-decoration: none;
}
.markdown-content :deep(a:hover) {
  text-decoration: underline;
}
.markdown-content :deep(hr) {
  border: none;
  border-top: 1px solid #e2e6ec;
  margin: 12px 0;
}
.markdown-content :deep(img) {
  max-width: 100%;
  border-radius: 6px;
}

/* 主持人提炼中气泡 */
.bubble-host-extracting-wrap {
  background: transparent;
  border-left-color: transparent;
  padding: 4px 0;
}
.bubble-host-extracting {
  background: linear-gradient(135deg, #eef0f8, #e8eaf6);
  border-radius: 12px;
  padding: 12px 20px;
  display: flex;
  align-items: center;
  gap: 10px;
  animation: pulse-bg 2s ease-in-out infinite;
}
.bubble-host-extracting .extracting-text {
  font-size: 13px;
  color: #5c6bc0;
}
.bubble-host-extracting .loading-dots {
  display: flex;
  gap: 4px;
}
.bubble-host-extracting .loading-dots span {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #5c6bc0;
  animation: dot-bounce 1.4s ease-in-out infinite;
}
.bubble-host-extracting .loading-dots span:nth-child(2) { animation-delay: 0.2s; }
.bubble-host-extracting .loading-dots span:nth-child(3) { animation-delay: 0.4s; }

@keyframes dot-bounce {
  0%, 80%, 100% { transform: scale(0.6); opacity: 0.5; }
  40% { transform: scale(1); opacity: 1; }
}
@keyframes pulse-bg {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.85; }
}

/* 主持人提炼完成气泡 */
.bubble-host-extract-done-wrap {
  background: transparent;
  border-left-color: transparent;
  padding: 4px 0;
}
.bubble-host-extract-done {
  background: #edf7ee;
  border-radius: 12px;
  padding: 10px 18px;
  color: #6ab04c;
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}
.extract-done-icon {
  font-size: 14px;
}
</style>
