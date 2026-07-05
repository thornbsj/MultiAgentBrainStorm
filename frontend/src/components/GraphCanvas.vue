<template>
  <div class="graph-container" ref="containerRef">
  </div>
</template>

<script setup>
import { ref, watch, onMounted, onUnmounted, nextTick } from 'vue'
import { useGraphStore } from '../stores/graph.js'
import { createLogger } from '../utils/logger.js'

const logger = createLogger('GraphCanvas')

const props = defineProps({
  viewMode: {
    type: String,
    default: 'graph'
  }
})

const emit = defineEmits(['node-click'])

const graphStore = useGraphStore()
const containerRef = ref(null)
let graphInstance = null

const NODE_COLORS = {
  topic: '#4f9cf9',
  subtopic: '#52c41a',
  conclusion: '#fa8c16'
}

function getNodeColor(node) {
  // 主持人创建的节点始终是蓝色
  if (node.created_by === 'host') return '#4f9cf9'

  // 主题节点（用户输入的根主题）始终是蓝色
  if (node.type === 'topic') return '#4f9cf9'

  // 已被打分
  if (node.is_discarded) {
    // 被舍弃：红色
    return '#ff4d4f'
  }

  // 判断节点是否被评分
  const hasEvalScores = node.eval_scores && Object.keys(node.eval_scores).length > 0

  if (!hasEvalScores) {
    // 未被打分：黄色
    return '#fadb14'
  }

  // 通过审批：绿色
  return '#52c41a'
}

function escapeHtml(str) {
  return String(str).replace(/[&<>"']/g, s => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[s]))
}

async function initGraph() {
  if (!containerRef.value) {
    logger.error('initGraph: containerRef is null')
    return
  }
  logger.debug('initGraph: container size:', containerRef.value.offsetWidth, 'x', containerRef.value.offsetHeight)
  try {
    const { Graph } = await import('@antv/g6')

    graphInstance = new Graph({
      container: containerRef.value,
      autoFit: {
        type: 'view',
        padding: 60,
      },
      layout: {
        type: 'radial',
        center: [0, 0],
        nodeSize: 30,
        linkDistance: 120,
        preventOverlap: true,
        strictRadial: false,
      },
      node: {
        type: 'circle',
        style: {
          size: (d) => {
            // 根据节点类型动态调整大小，避免单节点时过大
            const baseSize = 28
            const type = d.data?.type
            if (type === 'topic') return baseSize + 6
            if (type === 'subtopic') return baseSize + 2
            return baseSize
          },
          fill: (d) => {
            const node = graphStore.nodes.find(n => n.id === d.id)
            if (node) return getNodeColor(node)
            return NODE_COLORS[d.data?.type] || '#4f9cf9'
          },
          stroke: '#e2e6ec',
          lineWidth: 2,
          labelText: (d) => {
            const label = d.data?.label || ''
            return label.length > 10 ? label.slice(0, 10) + '…' : label
          },
          labelFill: '#1a202c',
          labelFontSize: 11,
          labelPlacement: 'bottom',
        },
      },
      edge: {
        type: 'quadratic',
        style: {
          stroke: '#c9cdd6',
          lineWidth: 1.5,
          endArrow: true,
        },
      },
      behaviors: ['drag-canvas', 'zoom-canvas', 'drag-element'],
      background: '#f7f8fa',
      transforms: ['process-parallel-edges'],
      plugins: [
        {
          key: 'default-tooltip',
          type: 'tooltip',
          trigger: 'hover',
          position: 'top-right',
          offset: [10, 10],
          enterable: false,
          onOpenChange: () => {},
          getContent: async (event, items) => {
            const item = items?.[0]
            if (!item) return ''
            const label = item.data?.label || ''
            return `<div style="max-width:360px;padding:6px 10px;background:#1a202c;color:#fff;border-radius:6px;font-size:12px;line-height:1.5;white-space:pre-wrap;word-break:break-word;box-shadow:0 4px 12px rgba(0,0,0,0.15);">${escapeHtml(label)}</div>`
          },
        },
      ],
    })

    graphInstance.on('node:click', (e) => {
      const nodeId = e.target?.id || e.itemId
      const nodeData = graphStore.nodes.find(n => n.id === nodeId)
      if (nodeData) {
        emit('node-click', nodeData)
      }
    })

    await graphInstance.render()
  } catch (err) {
    logger.error('Init failed:', err)
  }
}

async function updateGraph(data) {
  if (!graphInstance) {
    logger.warn('updateGraph: graphInstance is null')
    return
  }
  logger.debug('updateGraph: nodes=', data.nodes?.length || 0, 'edges=', data.edges?.length || 0)
  try {
    const g6Data = {
      nodes: (data.nodes || []).map(n => ({
        id: n.id,
        data: {
          label: n.label,
          type: n.type,
          description: n.description,
          votes: n.votes,
          eval_scores: n.eval_scores,
          is_discarded: n.is_discarded,
        }
      })),
      edges: (data.edges || []).map(e => ({
        source: e.source,
        target: e.target,
        id: `${e.source}-${e.target}`,
      }))
    }
    await graphInstance.setData(g6Data)
    await graphInstance.render()

    // 高亮新增节点
    const newIds = graphStore.newNodeIds
    if (newIds.length > 0) {
      for (const id of newIds) {
        try {
          graphInstance.setElementState(id, 'selected', true)
          setTimeout(() => {
            graphInstance?.setElementState(id, 'selected', false)
          }, 1500)
        } catch (e) { /* 节点可能尚未渲染 */ }
      }
    }
  } catch (err) {
    logger.error('Update failed:', err)
  }
}

// 监听图谱数据变化
watch(
  () => ({ nodes: graphStore.nodes, edges: graphStore.edges }),
  (newVal) => updateGraph(newVal),
  { deep: true }
)

// 监听视图模式切换，切换回图视图时重新渲染
watch(() => props.viewMode, async (newMode) => {
  logger.debug('viewMode changed to:', newMode)
  if (newMode === 'graph' && graphInstance) {
    logger.debug('Re-initializing graph after viewMode switch')
    // 等待 Vue 更新 DOM，让容器从 display:none 变为可见
    await nextTick()
    // 等待浏览器完成绘制
    await new Promise(r => setTimeout(r, 300))

    try {
      // 销毁旧实例并重新初始化
      logger.debug('Destroying old instance and re-initializing')
      await graphInstance.destroy()
      graphInstance = null
      await initGraph()

      // 重新填充数据
      if (graphStore.nodes.length > 0) {
        await updateGraph({ nodes: graphStore.nodes, edges: graphStore.edges })
      }
      logger.debug('Re-initialization completed')
    } catch (e) {
      logger.error('Re-initialization failed:', e)
    }
  } else if (newMode === 'tree') {
    logger.debug('Switched to tree view')
  }
})

onMounted(async () => {
  await initGraph()
  // 初始化后填充已有数据（修复导航回退后图谱不显示的问题）
  if (graphStore.nodes.length > 0) {
    await updateGraph({ nodes: graphStore.nodes, edges: graphStore.edges })
  }
})

onUnmounted(() => {
  graphInstance?.destroy()
  graphInstance = null
})
</script>

<style scoped>
.graph-container {
  flex: 1;
  overflow: hidden;
}
</style>
