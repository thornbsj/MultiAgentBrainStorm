<template>
  <Transition name="slide-right">
    <div v-if="node" class="node-detail-panel">
      <div class="panel-header">
        <span class="panel-title">节点详情</span>
        <button class="close-btn" @click="$emit('close')">✕</button>
      </div>

      <div class="panel-content">
        <!-- 节点基本信息 -->
        <div class="info-section">
          <div class="section-label">基本信息</div>
          
          <div class="info-row">
            <span class="info-label">ID</span>
            <span class="info-value mono">{{ node.id }}</span>
          </div>

          <div class="info-row">
            <span class="info-label">类型</span>
            <span class="info-value">
              <span class="type-badge" :class="node.type">{{ typeLabel(node.type) }}</span>
            </span>
          </div>

          <div class="info-row">
            <span class="info-label">标签</span>
            <span class="info-value">{{ node.label }}</span>
          </div>

          <div class="info-row" v-if="node.description">
            <span class="info-label">描述</span>
            <span class="info-value">{{ node.description }}</span>
          </div>

          <div class="info-row" v-if="node.created_at">
            <span class="info-label">创建时间</span>
            <span class="info-value">{{ formatTime(node.created_at) }}</span>
          </div>

          <div class="info-row" v-if="node.created_by">
            <span class="info-label">创建者</span>
            <span class="info-value">{{ node.created_by }}</span>
          </div>

          <div class="info-row" v-if="node.status">
            <span class="info-label">状态</span>
            <span class="info-value">
              <span class="status-badge" :class="node.status">{{ node.status }}</span>
            </span>
          </div>

          <div class="info-row" v-if="node.content_type">
            <span class="info-label">内容类型</span>
            <span class="info-value">{{ node.content_type }}</span>
          </div>
        </div>

        <!-- 评分信息 -->
        <div class="info-section" v-if="node.votes !== null && node.votes !== undefined">
          <div class="section-label">投票信息</div>
          <div class="info-row">
            <span class="info-label">票数</span>
            <span class="info-value votes">{{ node.votes }}</span>
          </div>
        </div>

        <!-- 评估分数 -->
        <NodeEvalScores :eval-scores="node.eval_scores" />

        <!-- 评估状态 -->
        <div class="info-section" v-if="node.eval_status">
          <div class="section-label">评估状态</div>
          <div class="info-row">
            <span class="info-label">评估状态</span>
            <span class="info-value">{{ node.eval_status }}</span>
          </div>
          <div class="info-row" v-if="node.eval_completed_at">
            <span class="info-label">完成时间</span>
            <span class="info-value">{{ formatTime(node.eval_completed_at) }}</span>
          </div>
        </div>

        <!-- 关系信息 -->
        <div class="info-section" v-if="node.parent_ids && node.parent_ids.length > 0">
          <div class="section-label">父节点</div>
          <div class="relation-list">
            <div v-for="parentId in node.parent_ids" :key="parentId" class="relation-item">
              <span class="relation-id mono">{{ parentId }}</span>
            </div>
          </div>
        </div>

        <div class="info-section" v-if="node.children_ids && node.children_ids.length > 0">
          <div class="section-label">子节点 ({{ node.children_ids.length }})</div>
          <div class="relation-list">
            <div v-for="childId in node.children_ids" :key="childId" class="relation-item">
              <span class="relation-id mono">{{ childId }}</span>
            </div>
          </div>
        </div>

        <!-- 引用信息 -->
        <QuoteList title="原始引用" :quotes="node.raw_quotes" />
        <QuoteList title="主持人引用" :quotes="node.host_quotes" />

        <!-- 其他属性 -->
        <div class="info-section" v-if="node.semantic_hash">
          <div class="section-label">语义哈希</div>
          <div class="info-row">
            <span class="info-value mono hash-value">{{ node.semantic_hash }}</span>
          </div>
        </div>

        <div class="info-section" v-if="node.is_discarded !== undefined">
          <div class="section-label">标记</div>
          <div class="info-row">
            <span class="info-label">已废弃</span>
            <span class="info-value">{{ node.is_discarded ? '是' : '否' }}</span>
          </div>
        </div>

        <div class="info-section" v-if="node.duplicate_of">
          <div class="info-row">
            <span class="info-label">重复于</span>
            <span class="info-value mono">{{ node.duplicate_of }}</span>
          </div>
        </div>

        <div class="info-section" v-if="node.original_content">
          <div class="section-label">原始内容</div>
          <div class="info-row">
            <span class="info-value">{{ node.original_content }}</span>
          </div>
        </div>

        <div class="info-section" v-if="node.agent_abstractions && node.agent_abstractions.length > 0">
          <div class="section-label">Agent抽象</div>
          <div class="abstraction-list">
            <div v-for="(abstraction, index) in node.agent_abstractions" :key="index" class="abstraction-item">
              {{ abstraction }}
            </div>
          </div>
        </div>
      </div>
    </div>
  </Transition>
</template>

<script setup>
import NodeEvalScores from './NodeEvalScores.vue'
import QuoteList from './QuoteList.vue'

const props = defineProps({
  node: {
    type: Object,
    default: null
  }
})

defineEmits(['close'])

function typeLabel(type) {
  return { topic: '主题', subtopic: '子主题', conclusion: '结论' }[type] || type
}

function formatTime(timestamp) {
  if (!timestamp) return ''
  const date = new Date(timestamp)
  return date.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit'
  })
}
</script>

<style scoped>
.node-detail-panel {
  display: flex;
  flex-direction: column;
  background: #f7f8fa;
  overflow: hidden;
}

.panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px;
  border-bottom: 1px solid #e2e6ec;
  flex-shrink: 0;
  background: #edf0f4;
}

.panel-title {
  font-size: 13px;
  font-weight: 600;
  color: #1a202c;
  text-transform: uppercase;
  letter-spacing: 1px;
}

.close-btn {
  background: none;
  border: none;
  color: #8896ab;
  cursor: pointer;
  font-size: 16px;
  padding: 0;
  width: 24px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  transition: all 0.2s;
}

.close-btn:hover {
  background: #e2e6ec;
  color: #1a202c;
}

.panel-content {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
}

.info-section {
  margin-bottom: 20px;
  padding-bottom: 16px;
  border-bottom: 1px solid #e2e6ec;
}

.info-section:last-child {
  border-bottom: none;
}

.section-label {
  font-size: 11px;
  font-weight: 600;
  color: #8896ab;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  margin-bottom: 10px;
}

.subsection-label {
  font-size: 10px;
  font-weight: 600;
  color: #8896ab;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  margin: 12px 0 8px 0;
}

.info-row {
  display: flex;
  align-items: flex-start;
  padding: 6px 0;
  gap: 12px;
}

.info-label {
  font-size: 12px;
  color: #8896ab;
  min-width: 80px;
  flex-shrink: 0;
}

.info-value {
  flex: 1;
  font-size: 12px;
  color: #1a202c;
  line-height: 1.5;
  word-break: break-word;
}

.info-value.mono {
  font-family: 'Courier New', monospace;
  font-size: 11px;
}

.info-value.votes {
  font-size: 16px;
  font-weight: 600;
  color: #fa8c16;
}

.hash-value {
  font-size: 10px;
  word-break: break-all;
}

.type-badge {
  display: inline-block;
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 4px;
  font-weight: 500;
}

.type-badge.topic {
  background: #dbeafe;
  color: #4f9cf9;
}

.type-badge.subtopic {
  background: #d1fae5;
  color: #52c41a;
}

.type-badge.conclusion {
  background: #fef3cd;
  color: #fa8c16;
}

.status-badge {
  display: inline-block;
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 4px;
  font-weight: 500;
}

.status-badge.raw {
  background: #e2e6ec;
  color: #5a6577;
}

.status-badge.active {
  background: #d1fae5;
  color: #52c41a;
}

.status-badge.discarded {
  background: #fee2e2;
  color: #ff4d4f;
}

.relation-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.relation-item {
  padding: 4px 8px;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  font-size: 11px;
}

.relation-id {
  color: #5a6577;
}

.abstraction-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.abstraction-item {
  padding: 6px 8px;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  font-size: 11px;
  color: #5a6577;
}

/* 动画 */
.slide-right-enter-active,
.slide-right-leave-active {
  transition: all 0.3s ease;
}

.slide-right-enter-from {
  transform: translateX(100%);
  opacity: 0;
}

.slide-right-leave-to {
  transform: translateX(100%);
  opacity: 0;
}
</style>
