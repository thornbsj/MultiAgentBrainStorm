<template>
  <div class="graph-panel">
    <div class="panel-header">
      <span class="panel-title">知识图谱</span>
      <div class="graph-legend">
        <span class="legend-item"><span class="legend-dot topic"></span>主题</span>
        <span class="legend-item"><span class="legend-dot conclusion"></span>结论</span>
        <span class="legend-sep">|</span>
        <span class="legend-item"><span class="legend-dot pending"></span>待审批</span>
        <span class="legend-item"><span class="legend-dot approved"></span>通过</span>
        <span class="legend-item"><span class="legend-dot rejected"></span>舍弃</span>
      </div>
      <div class="view-toggle">
        <button
          :class="['toggle-btn', { active: viewMode === 'graph' }]"
          @click="viewMode = 'graph'"
          title="图视图"
        >📊 图</button>
        <button
          :class="['toggle-btn', { active: viewMode === 'tree' }]"
          @click="viewMode = 'tree'"
          title="树状列表视图"
        >🌳 树</button>
      </div>
    </div>

    <!-- 图视图 -->
    <GraphCanvas
      v-show="viewMode === 'graph'"
      :view-mode="viewMode"
      @node-click="handleNodeClick"
    />

    <!-- 树状列表视图 -->
    <div v-show="viewMode === 'tree'" class="tree-container">
      <div v-if="treeNodes.length === 0" class="tree-empty">暂无图谱数据</div>
      <div v-else class="tree-list">
        <TreeNode
          v-for="node in treeNodes"
          :key="node.id"
          :node="node"
          :children="node.children"
          :selected-node="selectedNode"
          @select="selectedNode = $event"
        />
      </div>
    </div>

    <!-- 节点详情弹窗（仅在下钻模式下显示） -->
    <NodeDetailPopup
      :selected-node="selectedNode"
      :drill-down="drillDown"
      @close="selectedNode = null"
    />
  </div>
</template>

<script setup>
import { ref, watch, onMounted, computed } from 'vue'
import { useGraphStore } from '../stores/graph.js'
import { useSessionStore } from '../stores/session.js'
import TreeNode from './TreeNode.vue'
import GraphCanvas from './GraphCanvas.vue'
import NodeDetailPopup from './NodeDetailPopup.vue'
import { createLogger } from '../utils/logger.js'

const logger = createLogger('GraphPanel')

const props = defineProps({
  // 是否启用节点下钻（点击节点显示详情），默认启用
  drillDown: {
    type: Boolean,
    default: true
  }
})

const graphStore = useGraphStore()
const sessionStore = useSessionStore()
const selectedNode = ref(null)
const viewMode = ref('graph') // 'graph' | 'tree'

function handleNodeClick(nodeData) {
  if (!props.drillDown) return
  selectedNode.value = nodeData
}

onMounted(async () => {
  // 如果有活跃的 session，加载已有图谱
  if (sessionStore.sessionId) {
    await graphStore.loadGraph()
  }
})

// 监听 session 变化,切换时重新加载图谱
watch(
  () => sessionStore.sessionId,
  async (newId) => {
    if (newId) {
      // 会话刚启动时（图谱已被清空），跳过加载，等待 skills_ready 消息加载正确数据
      if (sessionStore.status === 'running' && graphStore.nodes.length === 0) {
        return
      }
      await graphStore.loadGraph()
    } else {
      graphStore.reset()
    }
  }
)

watch(
  () => sessionStore.phase,
  () => {
    if (sessionStore.sessionId) {
      graphStore.loadGraph()
    }
  }
)

// 将图谱数据转换为树形结构
const treeNodes = computed(() => {
  const nodes = graphStore.nodes
  const edges = graphStore.edges
  const newNodeIds = graphStore.newNodeIds

  if (nodes.length === 0) return []

  // 构建节点映射
  const nodeMap = {}
  nodes.forEach(n => {
    nodeMap[n.id] = {
      ...n,
      children: [],
      isNew: newNodeIds.includes(n.id)
    }
  })

  // 构建父子关系
  const childIds = new Set()
  edges.forEach(e => {
    if (nodeMap[e.source] && nodeMap[e.target]) {
      nodeMap[e.source].children.push(nodeMap[e.target])
      childIds.add(e.target)
    }
  })

  // 找出根节点(没有父节点的节点)
  const rootNodes = nodes
    .filter(n => !childIds.has(n.id))
    .map(n => nodeMap[n.id])

  return rootNodes
})
</script>

<style scoped>
.graph-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  position: relative;
}

.panel-header {
  display: flex;
  align-items: center;
  padding: 10px 16px;
  border-bottom: 1px solid #e2e6ec;
  flex-shrink: 0;
  gap: 12px;
}

.panel-title {
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 1px;
  color: #8896ab;
}

.graph-legend {
  display: flex;
  gap: 12px;
  margin-left: auto;
}

.view-toggle {
  display: flex;
  gap: 4px;
  margin-left: 12px;
}

.toggle-btn {
  background: transparent;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  padding: 3px 10px;
  font-size: 11px;
  color: #8896ab;
  cursor: pointer;
  transition: all 0.2s;
}

.toggle-btn:hover {
  border-color: #4f9cf9;
  color: #4f9cf9;
}

.toggle-btn.active {
  background: #dbeafe;
  border-color: #4f9cf9;
  color: #4f9cf9;
}
.legend-item {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  color: #8896ab;
}
.legend-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}
.legend-dot.topic { background: #4f9cf9; }
.legend-dot.conclusion { background: #fa8c16; }
.legend-dot.pending { background: #fadb14; }
.legend-dot.approved { background: #52c41a; }
.legend-dot.rejected { background: #ff4d4f; }
.legend-sep { color: #e2e6ec; font-size: 11px; }

.tree-container {
  flex: 1;
  overflow-y: auto;
  padding: 12px 16px;
}

.tree-empty {
  text-align: center;
  color: #8896ab;
  padding: 40px 20px;
  font-size: 13px;
}

.tree-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
</style>
