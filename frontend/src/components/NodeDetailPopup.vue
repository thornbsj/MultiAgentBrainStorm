<template>
  <Transition name="fade">
    <div v-if="drillDown && selectedNode" class="node-detail">
      <div class="detail-header">
        <span class="detail-type-badge" :class="selectedNode.type">{{ typeLabel(selectedNode.type) }}</span>
        <button class="detail-close" @click="emit('close')">✕</button>
      </div>
      <div class="detail-label">{{ selectedNode.label }}</div>
      <div v-if="selectedNode.description" class="detail-desc">{{ selectedNode.description }}</div>

      <!-- 审批状态 -->
      <div v-if="selectedNode.eval_status" class="detail-section">
        <div class="detail-section-label">评估状态</div>
        <div class="detail-status-row">
          <span class="detail-status-badge" :class="selectedNode.eval_status">{{ selectedNode.eval_status }}</span>
          <span v-if="selectedNode.eval_completed_at" class="detail-time">{{ formatTime(selectedNode.eval_completed_at) }}</span>
        </div>
      </div>

      <!-- 投票信息 -->
      <div v-if="selectedNode.votes !== null && selectedNode.votes !== undefined" class="detail-section">
        <div class="detail-section-label">投票信息</div>
        <div class="detail-votes">🗳️ 获得 {{ selectedNode.votes }} 票</div>
      </div>

      <!-- 评估分数 -->
      <div v-if="selectedNode.eval_scores && Object.keys(selectedNode.eval_scores).length > 0" class="detail-section">
        <div class="detail-section-label">评估分数</div>

        <!-- 总体评分 -->
        <div v-if="selectedNode.eval_scores.overall !== undefined" class="detail-score-row">
          <span class="detail-score-label">总体</span>
          <span class="detail-score-value highlight">{{ selectedNode.eval_scores.overall }}</span>
        </div>

        <!-- 维度平均分 -->
        <div v-if="selectedNode.eval_scores.dimension_averages" class="detail-dimension-scores">
          <div
            v-for="(score, dim) in selectedNode.eval_scores.dimension_averages"
            :key="dim"
            class="detail-score-row"
          >
            <span class="detail-score-label">{{ dimensionLabel(dim) }}</span>
            <span class="detail-score-value">
              {{ score }}
              <span v-if="selectedNode.eval_scores.dimension_min_max && selectedNode.eval_scores.dimension_min_max[dim]" class="detail-min-max">
                (min: {{ selectedNode.eval_scores.dimension_min_max[dim].min }}, max: {{ selectedNode.eval_scores.dimension_min_max[dim].max }})
              </span>
            </span>
          </div>
        </div>

        <!-- 各Agent评分 -->
        <div v-if="selectedNode.eval_scores.per_agent" class="detail-per-agent">
          <div class="detail-sub-label">各Agent评分</div>
          <div v-for="(agentData, agentId) in selectedNode.eval_scores.per_agent" :key="agentId" class="detail-agent-block">
            <div class="detail-agent-name">{{ agentId }}</div>
            <div
              v-for="(sd, dim) in agentData"
              :key="dim"
              class="detail-agent-score-row"
            >
              <span class="detail-agent-dim">{{ dimensionLabel(dim) }}</span>
              <span class="detail-agent-score-val">{{ sd.score }}</span>
              <span v-if="sd.comment" class="detail-agent-comment" :title="sd.comment">{{ sd.comment }}</span>
            </div>
          </div>
        </div>
      </div>

      <!-- 原始引用 -->
      <div v-if="selectedNode.raw_quotes && selectedNode.raw_quotes.length > 0" class="detail-section">
        <div class="detail-section-label">原始引用 ({{ selectedNode.raw_quotes.length }})</div>
        <div v-for="(q, i) in selectedNode.raw_quotes" :key="i" class="detail-quote">
          <div class="detail-quote-header">
            <span class="detail-quote-agent">{{ q.agent_id }}</span>
            <span v-if="q.turn_id" class="detail-quote-turn">{{ q.turn_id }}</span>
          </div>
          <div class="detail-quote-content">{{ q.quote }}</div>
        </div>
      </div>

      <!-- 主持人引用 -->
      <div v-if="selectedNode.host_quotes && selectedNode.host_quotes.length > 0" class="detail-section">
        <div class="detail-section-label">主持人引用 ({{ selectedNode.host_quotes.length }})</div>
        <div v-for="(q, i) in selectedNode.host_quotes" :key="i" class="detail-quote">
          <div class="detail-quote-header">
            <span class="detail-quote-agent">{{ q.agent_id }}</span>
            <span v-if="q.turn_id" class="detail-quote-turn">{{ q.turn_id }}</span>
          </div>
          <div class="detail-quote-content">{{ q.quote }}</div>
        </div>
      </div>

      <!-- Agent 抽象 -->
      <div v-if="selectedNode.agent_abstractions && selectedNode.agent_abstractions.length > 0" class="detail-section">
        <div class="detail-section-label">Agent抽象</div>
        <div v-for="(ab, i) in selectedNode.agent_abstractions" :key="i" class="detail-abstraction">{{ ab }}</div>
      </div>

      <!-- 废弃标记 -->
      <div v-if="selectedNode.is_discarded" class="detail-section">
        <div class="detail-section-label">标记</div>
        <span class="detail-discarded">已废弃</span>
      </div>
    </div>
  </Transition>
</template>

<script setup>
const props = defineProps({
  selectedNode: {
    type: Object,
    default: null
  },
  drillDown: {
    type: Boolean,
    default: true
  }
})

const emit = defineEmits(['close'])

function typeLabel(type) {
  return { topic: '主题', subtopic: '子主题', conclusion: '结论' }[type] || type
}

function dimensionLabel(dimension) {
  const labels = {
    novelty: '新颖性',
    impact: '影响力',
    feasibility: '可行性',
    reuse: '复用性'
  }
  return labels[dimension] || dimension
}

function formatTime(timestamp) {
  if (!timestamp) return ''
  return new Date(timestamp).toLocaleString('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit'
  })
}
</script>

<style scoped>
/* 节点详情弹窗 */
.node-detail {
  position: absolute;
  bottom: 16px;
  left: 16px;
  right: 16px;
  background: #edf0f4;
  border: 1px solid #e2e6ec;
  border-radius: 8px;
  padding: 14px;
  box-shadow: 0 4px 20px rgba(0,0,0,0.15);
}
.detail-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}
.detail-type-badge {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 4px;
}
.detail-type-badge.topic { background: #dbeafe; color: #4f9cf9; }
.detail-type-badge.conclusion { background: #fef3cd; color: #fa8c16; }
.detail-close {
  background: none;
  border: none;
  color: #8896ab;
  cursor: pointer;
  font-size: 14px;
  padding: 0;
}
.detail-label {
  font-size: 14px;
  font-weight: 600;
  color: #1a202c;
  margin-bottom: 6px;
}
.detail-desc {
  font-size: 12px;
  color: #5a6577;
  line-height: 1.5;
  margin-bottom: 6px;
}
.detail-votes {
  font-size: 12px;
  color: #fa8c16;
}

/* 弹窗动画 */
.fade-enter-active, .fade-leave-active { transition: opacity 0.2s, transform 0.2s; }
.fade-enter-from, .fade-leave-to { opacity: 0; transform: translateY(8px); }

/* 详情面板扩展样式 */
.detail-section {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid #e2e6ec;
}
.detail-section-label {
  font-size: 10px;
  font-weight: 600;
  color: #8896ab;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  margin-bottom: 6px;
}
.detail-sub-label {
  font-size: 10px;
  font-weight: 600;
  color: #8896ab;
  margin: 8px 0 6px 0;
}
.detail-status-row {
  display: flex;
  align-items: center;
  gap: 10px;
}
.detail-status-badge {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 4px;
  font-weight: 500;
}
.detail-status-badge.pending { background: #fef9c3; color: #fadb14; }
.detail-status-badge.completed { background: #d1fae5; color: #52c41a; }
.detail-time {
  font-size: 10px;
  color: #8896ab;
}
.detail-score-row {
  display: flex;
  align-items: center;
  padding: 3px 0;
  gap: 10px;
}
.detail-score-label {
  font-size: 11px;
  color: #8896ab;
  min-width: 50px;
}
.detail-score-value {
  font-size: 12px;
  color: #52c41a;
  font-weight: 600;
}
.detail-score-value.highlight {
  font-size: 16px;
  color: #4f9cf9;
  font-weight: 700;
}
.detail-min-max {
  font-size: 10px;
  font-weight: 400;
  color: #8896ab;
  margin-left: 4px;
}
.detail-per-agent {
  margin-top: 8px;
}
.detail-agent-block {
  margin-bottom: 8px;
  padding: 6px 8px;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
}
.detail-agent-name {
  font-size: 11px;
  font-weight: 600;
  color: #4f9cf9;
  margin-bottom: 4px;
}
.detail-agent-score-row {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  padding: 2px 0;
}
.detail-agent-dim {
  color: #8896ab;
  min-width: 50px;
}
.detail-agent-score-val {
  color: #52c41a;
  font-weight: 600;
  min-width: 24px;
}
.detail-agent-comment {
  flex: 1;
  color: #5a6577;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: help;
  font-size: 10px;
}
.detail-quote {
  margin-bottom: 8px;
  padding: 8px;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
}
.detail-quote:last-child { margin-bottom: 0; }
.detail-quote-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 4px;
}
.detail-quote-agent {
  font-size: 10px;
  font-weight: 600;
  color: #4f9cf9;
}
.detail-quote-turn {
  font-size: 9px;
  color: #8896ab;
  background: #edf0f4;
  padding: 1px 5px;
  border-radius: 3px;
}
.detail-quote-content {
  font-size: 11px;
  color: #5a6577;
  line-height: 1.5;
  white-space: pre-wrap;
}
.detail-abstraction {
  padding: 4px 6px;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  font-size: 11px;
  color: #5a6577;
  margin-bottom: 4px;
}
.detail-discarded {
  font-size: 11px;
  color: #ff4d4f;
  font-weight: 600;
}
</style>
