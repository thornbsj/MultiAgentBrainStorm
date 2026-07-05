<template>
  <div class="graph-detail-view">
    <!-- 左侧：图谱展示区 -->
    <div class="graph-section">
      <div class="section-header">
        <span class="section-title">知识图谱</span>
        <div class="header-actions">
          <button
            class="action-btn btn-export"
            :disabled="!sessionDone"
            :title="!sessionDone ? '仅会话结束后可导出' : '导出当前图谱为JSON文件'"
            @click="handleExportGraph"
          >💾 保存图谱</button>
          <label
            class="action-btn btn-import"
            title="从本地加载知识图谱"
          >
            📂 加载图谱
            <input
              type="file"
              accept=".json"
              ref="fileInputRef"
              @change="handleFileSelected($event)"
            />
          </label>
          <button
            class="action-btn btn-threshold"
            :disabled="!canEditThreshold"
            :title="sessionBusy ? '会话运行中无法设置' : (!hasScoredNodes ? '图谱中没有已评分的节点' : '设置评分阈值')"
            @click="openThresholdDialog"
          >⚙️ 评分阈值</button>
          <button
            class="action-btn btn-score"
            :disabled="!canScoreGraph"
            :title="scoringBusy ? '会话运行中无法评分' : (!hasGraphNodes ? '知识图谱为空，无法评分' : (scoringLoading ? '评分计算中...' : '计算知识图谱质量评分'))"
            @click="handleScoreGraph"
          >
            <span v-if="scoringLoading" class="spinner"></span>
            {{ scoringLoading ? '计算中...' : '📊 图谱评分' }}
          </button>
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
      <div v-show="viewMode === 'graph'" class="graph-container" ref="containerRef"></div>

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
            :threshold-config="thresholdConfig"
            :eval-t-overall="evalTOverall"
            @select="handleNodeSelect"
          />
        </div>
      </div>
    </div>

    <!-- 右侧：节点详情面板 -->
    <NodeDetailPanel 
      :node="selectedNode"
      @close="selectedNode = null"
    />

    <!-- 阈值配置对话框 -->
    <ThresholdConfigDialog
      :visible="showThresholdDialog"
      :threshold-config="thresholdConfig"
      :eval-t-overall="evalTOverall"
      @close="showThresholdDialog = false"
      @save="handleThresholdSave"
    />

    <!-- 图谱评分结果对话框 -->
    <GraphScoreDialog
      :visible="showScoreDialog"
      :score-result="scoreResult"
      :session-phase="scoreSessionPhase"
      :session-status="scoreSessionStatus"
      @close="showScoreDialog = false"
    />
  </div>
</template>

<script setup>
import TreeNode from '../components/TreeNode.vue'
import NodeDetailPanel from '../components/NodeDetailPanel.vue'
import ThresholdConfigDialog from '../components/ThresholdConfigDialog.vue'
import GraphScoreDialog from '../components/GraphScoreDialog.vue'
import { useGraphFeatures } from '../composables/useGraphFeatures.js'

const {
  containerRef,
  selectedNode,
  viewMode,
  fileInputRef,
  showScoreDialog,
  scoreResult,
  scoringLoading,
  scoreSessionPhase,
  scoreSessionStatus,
  showThresholdDialog,
  thresholdConfig,
  evalTOverall,
  hasGraphNodes,
  hasScoredNodes,
  sessionBusy,
  scoringBusy,
  canScoreGraph,
  canEditThreshold,
  sessionDone,
  treeNodes,
  handleNodeSelect,
  handleExportGraph,
  handleFileSelected,
  openThresholdDialog,
  handleThresholdSave,
  handleScoreGraph,
} = useGraphFeatures()
</script>

<style scoped>
.graph-detail-view {
  display: grid;
  grid-template-columns: 1fr 400px;
  height: 100%;
  background: #ffffff;
  overflow: hidden;
}

.graph-section {
  display: flex;
  flex-direction: column;
  border-right: 1px solid #e2e6ec;
  overflow: hidden;
}

.section-header {
  display: flex;
  align-items: center;
  padding: 12px 16px;
  border-bottom: 1px solid #e2e6ec;
  flex-shrink: 0;
  gap: 12px;
  background: #f7f8fa;
}

.section-title {
  font-size: 13px;
  font-weight: 600;
  color: #1a202c;
  text-transform: uppercase;
  letter-spacing: 1px;
}

.header-actions {
  display: flex;
  gap: 6px;
  margin-left: auto;
}

.action-btn {
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  padding: 4px 10px;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
  white-space: nowrap;
}

.btn-export {
  background: linear-gradient(135deg, #60a5fa, #3b82f6);
  color: #ffffff;
  border-color: #93c5fd;
}
.btn-export:hover:not(:disabled) {
  background: linear-gradient(135deg, #93c5fd, #60a5fa);
}
.btn-export:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.btn-import {
  background: linear-gradient(135deg, #a78bfa, #8b5cf6);
  color: #ffffff;
  border-color: #c4b5fd;
  position: relative;
  overflow: hidden;
  display: inline-flex;
  align-items: center;
}
.btn-import:hover {
  background: linear-gradient(135deg, #c4b5fd, #a78bfa);
}
.btn-import input[type="file"] {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  opacity: 0;
  cursor: pointer;
}

.btn-threshold {
  background: linear-gradient(135deg, #fbbf24, #f59e0b);
  color: #ffffff;
  border-color: #fcd34d;
}
.btn-threshold:hover:not(:disabled) {
  background: linear-gradient(135deg, #fcd34d, #fbbf24);
}
.btn-threshold:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.btn-score {
  background: linear-gradient(135deg, #34d399, #10b981);
  color: #ffffff;
  border-color: #6ee7b7;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.btn-score:hover:not(:disabled) {
  background: linear-gradient(135deg, #6ee7b7, #34d399);
}
.btn-score:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.spinner {
  display: inline-block;
  width: 10px;
  height: 10px;
  border: 2px solid rgba(255, 255, 255, 0.4);
  border-top-color: #ffffff;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.view-toggle {
  display: flex;
  gap: 4px;
  margin-left: auto;
}

.toggle-btn {
  background: transparent;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  padding: 4px 12px;
  font-size: 12px;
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

.graph-container {
  flex: 1;
  overflow: hidden;
}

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
