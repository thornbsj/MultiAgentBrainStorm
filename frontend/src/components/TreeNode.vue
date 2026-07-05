<template>
  <div class="tree-node">
    <div 
      :class="['node-content', { 'is-selected': isSelected, 'is-new': isNew }]"
      :style="{ paddingLeft: `${depth * 20}px` }"
      @click="handleClick"
    >
      <button 
        v-if="hasChildren" 
        class="collapse-btn"
        @click.stop="toggleCollapse"
      >
        {{ isCollapsed ? '▶' : '▼' }}
      </button>
      <span v-else class="collapse-btn-placeholder"></span>
      
      <span class="node-type-badge" :class="node.type">{{ typeLabel(node.type) }}</span>
      <span class="approval-status-badge" :class="getApprovalStatusClass">
        {{ getApprovalStatusLabel }}
      </span>
      <span class="node-label" :data-tooltip="node.label">{{ node.label }}</span>
      <span v-if="node.votes !== null && node.votes !== undefined" class="node-votes">
        🗳️ {{ node.votes }}
      </span>
    </div>

    <!-- 子节点 -->
    <Transition name="slide">
      <div v-if="hasChildren && !isCollapsed" class="children-container">
        <TreeNode
          v-for="child in children"
          :key="child.id"
          :node="child"
          :children="child.children"
          :depth="depth + 1"
          :selected-node="selectedNode"
          @select="$emit('select', $event)"
        />
      </div>
    </Transition>
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'

const props = defineProps({
  node: {
    type: Object,
    required: true
  },
  children: {
    type: Array,
    default: () => []
  },
  depth: {
    type: Number,
    default: 0
  },
  selectedNode: {
    type: Object,
    default: null
  },
  thresholdConfig: {
    type: Object,
    default: () => ({})
  },
  evalTOverall: {
    type: Number,
    default: 3.0
  }
})

const emit = defineEmits(['select'])

const isCollapsed = ref(false)

const hasChildren = computed(() => props.children && props.children.length > 0)
const isSelected = computed(() => props.selectedNode && props.selectedNode.id === props.node.id)
const isNew = computed(() => props.node.isNew)

// 审批状态判断
const getApprovalStatusClass = computed(() => {
  const node = props.node

  if (node.created_by === 'host') {
    return 'host-approved'
  }

  if (node.is_discarded) {
    return 'rejected'
  }

  const hasEvalScores = node.eval_scores && Object.keys(node.eval_scores).length > 0

  if (!hasEvalScores) {
    return 'pending'
  }

  // 如果有阈值配置，使用阈值判定
  if (Object.keys(props.thresholdConfig).length > 0) {
    const passed = checkNodeThreshold(node, props.thresholdConfig, props.evalTOverall)
    return passed ? 'approved' : 'rejected'
  }

  return 'approved'
})

const getApprovalStatusLabel = computed(() => {
  const node = props.node

  if (node.created_by === 'host') {
    return '主持人创建'
  }

  if (node.is_discarded) {
    return '被舍弃'
  }

  const hasEvalScores = node.eval_scores && Object.keys(node.eval_scores).length > 0

  if (!hasEvalScores) {
    return '待审批'
  }

  // 如果有阈值配置，使用阈值判定
  if (Object.keys(props.thresholdConfig).length > 0) {
    const passed = checkNodeThreshold(node, props.thresholdConfig, props.evalTOverall)
    return passed ? '通过审批' : '未达阈值'
  }

  return '通过审批'
})

// 阈值判定函数（与标准轮逻辑一致）
function checkNodeThreshold(node, thresholds, overallThreshold) {
  if (!node.eval_scores || !node.eval_scores.dimension_averages) {
    return true // 无评分数据，保留
  }
  
  const dimAverages = node.eval_scores.dimension_averages
  
  let allPassed = true
  let sumForOverall = 0
  let countForOverall = 0
  
  for (const [dimKey, threshold] of Object.entries(thresholds)) {
    // 边缘情况：节点缺失此维度评分，跳过
    if (dimAverages[dimKey] === undefined || dimAverages[dimKey] === null) {
      continue
    }
    
    // 该维度分数低于阈值，判定不通过
    if (dimAverages[dimKey] < threshold) {
      allPassed = false
    }
    
    // 计入总体平均分
    sumForOverall += dimAverages[dimKey]
    countForOverall++
  }
  
  // 计算实际有分数的维度平均分
  const overallAverage = countForOverall > 0 ? sumForOverall / countForOverall : 0
  
  // 严格AND判定：所有维度均需达标 且 总体平均分≥阈值
  return allPassed && overallAverage >= overallThreshold
}

function typeLabel(type) {
  return { topic: '主题', subtopic: '子主题', conclusion: '结论' }[type] || type
}

function handleClick() {
  emit('select', props.node)
}

function toggleCollapse() {
  isCollapsed.value = !isCollapsed.value
}
</script>

<style scoped>
.tree-node {
  display: flex;
  flex-direction: column;
}

.node-content {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.2s;
  margin-bottom: 4px;
}

.node-content:hover {
  background: #edf0f4;
  border-color: #c9cdd6;
}

.node-content.is-selected {
  background: #dbeafe;
  border-color: #4f9cf9;
  box-shadow: 0 0 0 1px #4f9cf9;
}

.node-content.is-new {
  animation: pulse 1.5s ease-in-out;
}

@keyframes pulse {
  0%, 100% { box-shadow: 0 0 0 0 rgba(79, 156, 249, 0.4); }
  50% { box-shadow: 0 0 0 8px rgba(79, 156, 249, 0); }
}

.collapse-btn {
  background: none;
  border: none;
  color: #8896ab;
  font-size: 10px;
  cursor: pointer;
  padding: 0;
  width: 16px;
  height: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 3px;
  transition: all 0.2s;
  flex-shrink: 0;
}

.collapse-btn:hover {
  background: #e2e6ec;
  color: #4f9cf9;
}

.collapse-btn-placeholder {
  width: 16px;
  flex-shrink: 0;
}

.node-type-badge {
  font-size: 10px;
  padding: 2px 6px;
  border-radius: 3px;
  font-weight: 500;
  flex-shrink: 0;
}

.node-type-badge.topic {
  background: #dbeafe;
  color: #4f9cf9;
}

.node-type-badge.subtopic {
  background: #d1fae5;
  color: #52c41a;
}

.node-type-badge.conclusion {
  background: #fef3cd;
  color: #fa8c16;
}

.approval-status-badge {
  font-size: 10px;
  padding: 2px 6px;
  border-radius: 3px;
  font-weight: 500;
  flex-shrink: 0;
}

.approval-status-badge.pending {
  background: #fef9c3;
  color: #c4ac12;
}

.approval-status-badge.rejected {
  background: #fee2e2;
  color: #ff4d4f;
}

.approval-status-badge.approved {
  background: #d1fae5;
  color: #52c41a;
}

.approval-status-badge.host-approved {
  background: #dbeafe;
  color: #4f9cf9;
}

/* 未达阈值样式（与rejected相同） */
.approval-status-badge.rejected {
  background: #fee2e2;
  color: #ff4d4f;
}

.node-label {
  flex: 1;
  font-size: 12px;
  color: #1a202c;
  line-height: 1.4;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  position: relative;
}

.node-label[data-tooltip]:hover::after {
  content: attr(data-tooltip);
  position: absolute;
  left: 0;
  bottom: calc(100% + 6px);
  max-width: 360px;
  padding: 6px 10px;
  background: #1a202c;
  color: #fff;
  border-radius: 6px;
  font-size: 12px;
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-word;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
  z-index: 1000;
  pointer-events: none;
}

.node-votes {
  font-size: 11px;
  color: #fa8c16;
  flex-shrink: 0;
}

.children-container {
  margin-left: 8px;
  border-left: 2px solid #e2e6ec;
  padding-left: 8px;
}

/* 折叠动画 */
.slide-enter-active,
.slide-leave-active {
  transition: all 0.3s ease;
  max-height: 2000px;
  overflow: hidden;
}

.slide-enter-from,
.slide-leave-to {
  max-height: 0;
  opacity: 0;
}
</style>
