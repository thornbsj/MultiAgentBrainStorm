<template>
  <!-- Auto 模式向导 -->
  <div v-if="visible" class="modal-overlay">
    <div class="modal-content auto-wizard-modal">
      <div class="modal-header">
        <h3>Auto 模式</h3>
        <button class="modal-close" @click="handleExitAutoWizard">&#215;</button>
      </div>
      <!-- 步骤指示器 -->
      <WizardStepIndicator :steps="autoSteps" :current-step="autoStep" />
      <div class="modal-body">
        <WizardSteps
          :auto-step="autoStep"
          :topic-description="topicDescription"
          :gen-loading="genLoading.desc"
          :dimensions="localGenDimensions"
          :dims-loading="genLoading.dims"
          @update:topic-description="$emit('update:topicDescription', $event)"
          @generate="handleGenDescriptionLocal"
          @generate-dims="handleGenDimensionsLocal"
          @open-dimension-config="$emit('open-dimension-config')"
          @gen-agents="handleAutoGenAgents"
          @open-warm-start="$emit('open-warm-start')"
          @start="handleAutoStart"
        />
      </div>
      <div class="modal-footer">
        <button class="btn btn-ghost" @click="handleExitAutoWizard">退出 Auto 模式</button>
        <button
          v-if="autoStep > 0"
          class="btn btn-ghost"
          @click="autoStep--"
        >上一步</button>
        <button
          v-if="autoStep < 3"
          class="btn btn-primary"
          :disabled="(autoStep === 0 && genLoading.desc) || (autoStep === 1 && genLoading.dims)"
          @click="autoStep++"
        >下一步</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useAgentsStore } from '../stores/agents.js'
import { useSessionStore } from '../stores/session.js'
import { sessionApi, dimensionApi } from '../api/index.js'
import { createLogger } from '../utils/logger.js'
import WizardStepIndicator from './WizardStepIndicator.vue'
import WizardSteps from './WizardSteps.vue'

const logger = createLogger('AutoWizard')

const agentsStore = useAgentsStore()
const sessionStore = useSessionStore()

const props = defineProps({
  visible: {
    type: Boolean,
    default: false
  },
  topic: {
    type: String,
    default: ''
  },
  topicDescription: {
    type: String,
    default: ''
  },
  warmStartAnchors: {
    type: String,
    default: ''
  },
  config: {
    type: Object,
    required: true
  }
})

const emit = defineEmits([
  'update:visible',
  'update:topicDescription',
  'update:warmStartAnchors',
  'start',
  'close',
  'open-agent-generate',
  'open-dimension-config',
  'open-warm-start'
])

// ── Internal state ──
const autoStep = ref(0)
const autoSteps = ['主题描述', '评分标准', '生成Agent', '开始风暴']
const localGenDimensions = ref([])
const genLoading = ref({ desc: false, dims: false })

// ── Public API for parent ──

function startWizard() {
  autoStep.value = 0
  localGenDimensions.value = props.config.eval_dimensions.map(d => ({ ...d }))
  // 自动触发第一步的生成
  handleGenDescriptionLocal()
}

function isWizardActive() {
  return props.visible || autoStep.value === 2
}

function handleAgentGenerated() {
  // Agent 生成完成后，回到向导的下一步
  if (props.visible || autoStep.value === 2) {
    emit('update:visible', true)
    autoStep.value = 3
  }
}

// ── Internal functions ──

async function handleGenDescriptionLocal() {
  if (!props.topic.trim()) return
  if (props.topicDescription.trim() && !genLoading.value.desc) {
    if (!confirm('将覆盖当前内容，是否继续？')) return
  }
  genLoading.value.desc = true
  try {
    const resp = await sessionApi.generateDescription(props.topic)
    const desc = resp.data.description || ''
    emit('update:topicDescription', desc)
  } catch (e) {
    const detail = e.response?.data?.detail || e.message || '生成失败'
    alert('自动生成主题描述失败：' + detail + '\n\n你可以手动填写或点击「自动生成」重试。')
  } finally {
    genLoading.value.desc = false
  }
}

async function handleGenDimensionsLocal() {
  if (!props.topic.trim()) return
  genLoading.value.dims = true
  try {
    const resp = await dimensionApi.generate(props.topic, props.topicDescription)
    const dims = resp.data.dimensions || []
    localGenDimensions.value = dims
    props.config.eval_dimensions = dims.map(d => ({ ...d }))
    await dimensionApi.save(dims)
  } catch (e) {
    const detail = e.response?.data?.detail || e.message || '生成失败'
    alert('自动生成评分维度失败：' + detail + '\n\n你可以手动配置或点击「自动生成」重试。')
  } finally {
    genLoading.value.dims = false
  }
}

async function handleAutoGenAgents() {
  emit('open-agent-generate')
  emit('update:visible', false)
}

function handleAutoStart() {
  emit('update:visible', false)
  // 同步 eval_dimensions
  if (localGenDimensions.value.length > 0) {
    props.config.eval_dimensions = localGenDimensions.value.map(d => ({ ...d }))
  }
  emit('start')
}

function handleExitAutoWizard() {
  emit('update:visible', false)
  // 已生成的内容保留在 textarea/配置中
}

defineExpose({
  startWizard,
  isWizardActive,
  handleAgentGenerated
})
</script>

<style scoped>
.modal-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.35);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

.modal-content {
  background: #ffffff;
  border-radius: 8px;
  max-width: 680px;
  width: 90%;
  max-height: 80vh;
  display: flex;
  flex-direction: column;
  box-shadow: 0 4px 20px rgba(0, 0, 0, 0.15);
}

.auto-wizard-modal .modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 20px;
  border-bottom: 1px solid #e2e6ec;
}

.auto-wizard-modal .modal-header h3 {
  margin: 0;
  color: #1a202c;
  font-size: 16px;
}

.modal-close {
  background: none;
  border: none;
  color: #8896ab;
  font-size: 24px;
  cursor: pointer;
  padding: 0;
  width: 30px;
  height: 30px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  transition: all 0.2s;
}
.modal-close:hover {
  background: #e2e6ec;
  color: #1a202c;
}

.auto-wizard-modal .modal-body {
  padding: 20px;
  overflow-y: auto;
  flex: 1;
}

.auto-wizard-modal .modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  padding: 16px 20px;
  border-top: 1px solid #e2e6ec;
}
</style>
