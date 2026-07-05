<template>
  <div v-if="visible" class="threshold-overlay" @click.self="handleClose">
    <div class="threshold-dialog">
      <div class="dialog-header">
        <h3>评分阈值配置</h3>
        <button class="modal-close" @click="handleClose">×</button>
      </div>
      <div class="dialog-body">
        <p class="hint">调整各维度阈值以改变节点审批状态判定（仅影响当前视图，不修改图谱数据）</p>

        <div v-if="Object.keys(editableThresholds).length === 0" class="empty">加载中...</div>
        <div v-else class="threshold-list">
          <!-- 总体平均分阈值 -->
          <div class="threshold-item overall-item">
            <span class="dim-label">总体平均分</span>
            <div class="dim-input-wrapper">
              <input 
                type="number" 
                v-model.number="localEvalTOverall" 
                class="dim-threshold-input" 
                min="1" 
                max="5" 
                step="0.1" 
              />
              <span class="dim-hint">所有维度平均分需 ≥ 此值</span>
            </div>
          </div>

          <!-- 各维度阈值 -->
          <div v-for="(value, key) in editableThresholds" :key="key" class="threshold-item">
            <span class="dim-label">{{ getDimensionLabel(key) }}</span>
            <div class="dim-input-wrapper">
              <input 
                type="number" 
                v-model.number="editableThresholds[key]" 
                class="dim-threshold-input" 
                min="1" 
                max="5" 
                step="0.1" 
              />
              <span class="dim-hint">{{ getDimensionDescription(key) }}</span>
            </div>
          </div>
        </div>

        <div class="dialog-info">
          <p>💡 判定规则：所有有评分的维度均需达到阈值，且总体平均分 ≥ 总体阈值</p>
          <p>💡 缺失某维度评分的节点，该维度不参与判定</p>
        </div>
      </div>
      <div class="dialog-footer">
        <button class="btn btn-ghost" @click="handleClose">取消</button>
        <button class="btn btn-reset" @click="handleReset">恢复默认</button>
        <button class="btn btn-primary" @click="handleSave">应用阈值</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'
import { dimensionApi } from '../api/index.js'
import { createLogger } from '../utils/logger.js'

const logger = createLogger('ThresholdConfig')

const props = defineProps({
  visible: { type: Boolean, default: false },
  thresholdConfig: { type: Object, default: () => ({}) },
  evalTOverall: { type: Number, default: 3.0 }
})

const emit = defineEmits(['close', 'save'])

const editableThresholds = ref({})
const localEvalTOverall = ref(3.0)
const dimensionLabels = ref({})
const dimensionDescriptions = ref({})

// 当对话框打开时，初始化编辑数据
watch(() => props.visible, async (newVal) => {
  if (newVal) {
    editableThresholds.value = { ...props.thresholdConfig }
    localEvalTOverall.value = props.evalTOverall
    await loadDimensionInfo()
  }
})

async function loadDimensionInfo() {
  try {
    const resp = await dimensionApi.get()
    const dimensions = resp.data.dimensions || []
    
    // 存储维度标签和描述
    dimensions.forEach(dim => {
      dimensionLabels.value[dim.key] = dim.label
      dimensionDescriptions.value[dim.key] = dim.description
      
      // 如果该维度在阈值配置中，更新其默认值
      if (editableThresholds.value[dim.key] !== undefined) {
        editableThresholds.value[dim.key] = dim.threshold
      }
    })
  } catch (e) {
    logger.warn('加载维度信息失败:', e)
  }
}

function getDimensionLabel(key) {
  return dimensionLabels.value[key] || key
}

function getDimensionDescription(key) {
  return dimensionDescriptions.value[key] || ''
}

function handleReset() {
  // 恢复为2.0默认值
  Object.keys(editableThresholds.value).forEach(key => {
    editableThresholds.value[key] = 2.0
  })
  localEvalTOverall.value = 3.0
}

function handleSave() {
  emit('save', { ...editableThresholds.value }, localEvalTOverall.value)
  emit('close')
}

function handleClose() {
  emit('close')
}
</script>

<style scoped>
.threshold-overlay {
  position: fixed;
  inset: 0;
  z-index: 1000;
  background: rgba(0, 0, 0, 0.35);
  display: flex;
  align-items: center;
  justify-content: center;
  backdrop-filter: blur(4px);
}

.threshold-dialog {
  background: #f0f2f5;
  border: 1px solid #e2e6ec;
  border-radius: 12px;
  width: 650px;
  max-width: 90vw;
  max-height: 80vh;
  display: flex;
  flex-direction: column;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.15);
}

.dialog-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 20px;
  border-bottom: 1px solid #e2e6ec;
}

.dialog-header h3 {
  margin: 0;
  color: #374151;
  font-size: 15px;
}

.modal-close {
  background: none;
  border: none;
  color: #8896ab;
  font-size: 22px;
  cursor: pointer;
  padding: 0;
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  transition: all 0.2s;
}
.modal-close:hover {
  background: #e2e6ec;
  color: #374151;
}

.dialog-body {
  padding: 16px 20px;
  overflow-y: auto;
  flex: 1;
}

.hint {
  font-size: 12px;
  color: #8896ab;
  margin: 0 0 12px;
}

.empty {
  text-align: center;
  color: #8896ab;
  padding: 30px;
  font-size: 13px;
}

.threshold-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.threshold-item {
  display: flex;
  align-items: center;
  gap: 12px;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 6px;
  padding: 10px 14px;
}

.threshold-item.overall-item {
  background: #fef3cd;
  border-color: #fcd34d;
}

.dim-label {
  font-size: 13px;
  font-weight: 600;
  color: #374151;
  min-width: 100px;
}

.dim-input-wrapper {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 10px;
}

.dim-threshold-input {
  width: 70px;
  background: #f7f8fa;
  border: 1px solid #e2e6ec;
  border-radius: 3px;
  padding: 6px 8px;
  color: #1a202c;
  font-size: 13px;
  outline: none;
  text-align: center;
}

.dim-threshold-input:focus {
  border-color: #4f9cf9;
}

.dim-hint {
  font-size: 11px;
  color: #8896ab;
  flex: 1;
}

.dialog-info {
  margin-top: 16px;
  padding: 12px;
  background: #dbeafe;
  border: 1px solid #93c5fd;
  border-radius: 6px;
}

.dialog-info p {
  font-size: 11px;
  color: #1e40af;
  margin: 4px 0;
  line-height: 1.5;
}

.dialog-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding: 14px 20px;
  border-top: 1px solid #e2e6ec;
}

.btn {
  padding: 8px 16px;
  border-radius: 6px;
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
  border: 1px solid transparent;
}

.btn-ghost {
  background: transparent;
  border-color: #e2e6ec;
  color: #8896ab;
}
.btn-ghost:hover {
  background: #f7f8fa;
  border-color: #c9cdd6;
}

.btn-reset {
  background: transparent;
  border-color: #fca5a5;
  color: #dc2626;
}
.btn-reset:hover {
  background: #fee2e2;
  border-color: #f87171;
}

.btn-primary {
  background: linear-gradient(135deg, #60a5fa, #3b82f6);
  color: #ffffff;
  border-color: #93c5fd;
}
.btn-primary:hover {
  background: linear-gradient(135deg, #93c5fd, #60a5fa);
}
</style>
