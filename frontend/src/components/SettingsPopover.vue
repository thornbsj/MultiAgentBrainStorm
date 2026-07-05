<template>
  <div class="settings-popover-root" ref="rootRef">
    <button
      ref="triggerRef"
      type="button"
      class="btn-settings-gear"
      :title="isOpen ? '关闭设置' : '打开发散/通用参数设置'"
      @click.stop="toggleOpen"
    >
      <span class="gear-icon" :class="{ 'gear-open': isOpen }">⚙</span>
      <span class="gear-label">设置</span>
    </button>

    <Teleport to="body">
      <Transition name="popover-fade">
        <div
          v-if="isOpen"
          class="settings-card"
          :style="cardStyle"
          @click.stop
        >
          <div class="settings-card-header">
            <span class="settings-card-title">参数设置</span>
            <button
              type="button"
              class="settings-card-close"
              title="关闭"
              @click="isOpen = false"
            >×</button>
          </div>

        <div class="settings-card-body">
          <!-- 通用 -->
          <div class="settings-group">
            <div class="settings-group-title">通用</div>

            <label class="settings-row">
              <span class="settings-row-label" :title="WORKING_MEMORY_WINDOW_TIP">记忆窗口</span>
              <input
                type="number"
                :value="workingMemoryWindow"
                @input="workingMemoryWindow = toNum($event.target.value, 3)"
                min="1" max="10"
                :disabled="isSessionActive"
                :title="isSessionActive ? SESSION_LOCK_TIP : '工作记忆窗口大小（1~10）'"
              />
            </label>

            <label class="settings-row">
              <span class="settings-row-label" :title="SIMILARITY_TIP">相似度阈值</span>
              <input
                type="number"
                :value="similarityThreshold"
                @input="similarityThreshold = toNum($event.target.value, 0.85)"
                min="0.5" max="1.0" step="0.05"
                :disabled="isSessionActive"
                :title="isSessionActive ? SESSION_LOCK_TIP : '发散轮结论去重的语义相似度阈值（0.5~1.0）'"
              />
            </label>
          </div>

          <!-- 策略观点数量 -->
          <div class="settings-group">
            <div class="settings-group-title">策略观点数量</div>
            <p class="settings-group-hint">每个 Agent 在对应策略下单次最多输出的观点数（0 = 不允许）</p>

            <label class="settings-row">
              <span class="settings-row-label">发散原创</span>
              <input
                type="number"
                :value="divergeMaxOriginal"
                @input="divergeMaxOriginal = toNum($event.target.value, 2)"
                min="0" max="10"
                :disabled="strategyLocked"
                :title="strategyLocked ? STRATEGY_LOCK_TIP : '发散策略：原创观点数'"
              />
            </label>

            <label class="settings-row">
              <span class="settings-row-label">发散衍生</span>
              <input
                type="number"
                :value="divergeMaxDerivative"
                @input="divergeMaxDerivative = toNum($event.target.value, 1)"
                min="0" max="10"
                :disabled="strategyLocked"
                :title="strategyLocked ? STRATEGY_LOCK_TIP : '发散策略：衍生观点数'"
              />
            </label>

            <label class="settings-row">
              <span class="settings-row-label">深耕衍生</span>
              <input
                type="number"
                :value="deepCultivateMaxDerivative"
                @input="deepCultivateMaxDerivative = toNum($event.target.value, 2)"
                min="0" max="10"
                :disabled="strategyLocked"
                :title="strategyLocked ? STRATEGY_LOCK_TIP : '垂直深耕策略：衍生观点数'"
              />
            </label>

            <label class="settings-row">
              <span class="settings-row-label">深耕原创</span>
              <input
                type="number"
                :value="deepCultivateMaxOriginal"
                @input="deepCultivateMaxOriginal = toNum($event.target.value, 1)"
                min="0" max="10"
                :disabled="strategyLocked"
                :title="strategyLocked ? STRATEGY_LOCK_TIP : '垂直深耕策略：原创观点数'"
              />
            </label>
          </div>
        </div>
      </div>
    </Transition>
    </Teleport>
  </div>
</template>

<script setup>
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'

const SESSION_LOCK_TIP = '会话进行中，该参数将在下次启动时生效'
const STRATEGY_LOCK_TIP = '仅在空闲或调试暂停时可修改'
const WORKING_MEMORY_WINDOW_TIP = '工作记忆窗口大小（1~10）。注：当前后端引擎未读取此值，仅作占位保留'
const SIMILARITY_TIP = '发散轮结论去重的语义相似度阈值（0.5~1.0）'

const props = defineProps({
  modelValue: { type: Object, required: true },
  isRunning: { type: Boolean, default: false },
  isPaused: { type: Boolean, default: false },
  debugWaitingStep: { type: Boolean, default: false },
})

const emit = defineEmits(['update:modelValue'])

function patchModel(patch) {
  emit('update:modelValue', { ...props.modelValue, ...patch })
}

// 把 input[type=number] 的字符串值解析为数值；空串/非法值时回落到 fallback
function toNum(raw, fallback) {
  if (raw === '' || raw === null || raw === undefined) return fallback
  const n = Number(raw)
  return Number.isFinite(n) ? n : fallback
}

// ── 字段 computed（避免在 prop 上直接使用 v-model） ──
const workingMemoryWindow = computed({
  get: () => props.modelValue.working_memory_window,
  set: (v) => patchModel({ working_memory_window: v }),
})
const similarityThreshold = computed({
  get: () => props.modelValue.conclusion_similarity_threshold,
  set: (v) => patchModel({ conclusion_similarity_threshold: v }),
})
const divergeMaxOriginal = computed({
  get: () => props.modelValue.diverge_max_original,
  set: (v) => patchModel({ diverge_max_original: v }),
})
const divergeMaxDerivative = computed({
  get: () => props.modelValue.diverge_max_derivative,
  set: (v) => patchModel({ diverge_max_derivative: v }),
})
const deepCultivateMaxDerivative = computed({
  get: () => props.modelValue.deep_cultivate_max_derivative,
  set: (v) => patchModel({ deep_cultivate_max_derivative: v }),
})
const deepCultivateMaxOriginal = computed({
  get: () => props.modelValue.deep_cultivate_max_original,
  set: (v) => patchModel({ deep_cultivate_max_original: v }),
})

const isOpen = ref(false)
const rootRef = ref(null)
const triggerRef = ref(null)

// 按钮在视口中的坐标（用于 fixed 定位浮层卡片）
const anchorLeft = ref(0)
const anchorTop = ref(0)

const CARD_GAP = 8 // 按钮与卡片之间的间距（px）

function toggleOpen() {
  if (!isOpen.value) {
    // 打开前刷新锚点坐标（按钮可能因窗口滚动/缩放而移位）
    if (triggerRef.value) {
      const rect = triggerRef.value.getBoundingClientRect()
      anchorLeft.value = rect.left
      anchorTop.value = rect.top
    }
  }
  isOpen.value = !isOpen.value
}

const cardStyle = computed(() => ({
  position: 'fixed',
  left: `${anchorLeft.value}px`,
  bottom: `${window.innerHeight - anchorTop.value + CARD_GAP}px`,
}))

const isSessionActive = computed(() => props.isRunning || props.isPaused)
const strategyLocked = computed(() => isSessionActive.value && !props.debugWaitingStep)

function onDocClick(e) {
  if (!isOpen.value) return
  if (!rootRef.value) return
  if (!rootRef.value.contains(e.target)) {
    isOpen.value = false
  }
}
function onEsc(e) {
  if (e.key === 'Escape' && isOpen.value) isOpen.value = false
}
function onResize() {
  // 视口变化时 anchorLeft/Top 失效，直接关闭浮层避免错位
  if (isOpen.value) isOpen.value = false
}

onMounted(() => {
  document.addEventListener('click', onDocClick, true)
  document.addEventListener('keydown', onEsc)
  window.addEventListener('resize', onResize)
})
onBeforeUnmount(() => {
  document.removeEventListener('click', onDocClick, true)
  document.removeEventListener('keydown', onEsc)
  window.removeEventListener('resize', onResize)
})

// 会话启动瞬间自动关闭浮层（避免配置被启动请求读走后用户继续改）
watch(isSessionActive, (v) => {
  if (v) isOpen.value = false
})
</script>

<style scoped>
.settings-popover-root {
  position: relative;
  display: flex;
  align-items: center;
  flex-shrink: 0;
}

.btn-settings-gear {
  display: flex;
  align-items: center;
  gap: 4px;
  background: transparent;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  color: #5a6577;
  font-size: 11px;
  padding: 4px 8px;
  cursor: pointer;
  transition: all 0.2s;
  white-space: nowrap;
}
.btn-settings-gear:hover {
  border-color: #4f9cf9;
  color: #4f9cf9;
  background: rgba(79, 156, 249, 0.05);
}
.gear-icon {
  display: inline-block;
  font-size: 14px;
  line-height: 1;
  transition: transform 0.35s ease;
}
.gear-icon.gear-open { transform: rotate(90deg); }
.gear-label { font-size: 11px; }

.settings-card {
  width: 320px;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 8px;
  box-shadow: 0 8px 24px rgba(20, 30, 50, 0.18);
  z-index: 9999;
  padding: 12px 14px;
  color: #374151;
}

.settings-card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 8px;
  border-bottom: 1px solid #eef1f5;
  margin-bottom: 8px;
}
.settings-card-title {
  font-size: 13px;
  font-weight: 600;
  color: #1a202c;
}
.settings-card-close {
  background: transparent;
  border: none;
  color: #8896ab;
  font-size: 20px;
  line-height: 1;
  cursor: pointer;
  padding: 0 4px;
  border-radius: 3px;
  transition: all 0.15s;
}
.settings-card-close:hover { background: #eef1f5; color: #374151; }

.settings-card-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.settings-group { display: flex; flex-direction: column; gap: 6px; }
.settings-group-title {
  font-size: 11px;
  font-weight: 600;
  color: #4f9cf9;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}
.settings-group-hint {
  font-size: 10px;
  color: #8896ab;
  margin: 0;
  line-height: 1.4;
}

.settings-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 4px 0;
  font-size: 12px;
  color: #374151;
  cursor: pointer;
}
.settings-row-label {
  flex: 1;
  color: #5a6577;
  font-size: 12px;
}
.settings-row input[type="number"] {
  width: 70px;
  background: #f7f8fa;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  padding: 4px 6px;
  color: #1a202c;
  font-size: 12px;
  text-align: center;
  outline: none;
  transition: all 0.15s;
}
.settings-row input[type="number"]:focus {
  border-color: #4f9cf9;
  background: #ffffff;
}
.settings-row input[type="number"]:disabled {
  opacity: 0.45;
  cursor: not-allowed;
  background: #eef1f5;
}

/* 过渡 */
.popover-fade-enter-active,
.popover-fade-leave-active {
  transition: opacity 0.15s ease, transform 0.15s ease;
}
.popover-fade-enter-from,
.popover-fade-leave-to {
  opacity: 0;
  transform: translateY(6px);
}
</style>
