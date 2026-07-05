<template>
  <Transition name="fade-overlay">
    <div v-if="visible" class="score-dialog-overlay" @click.self="$emit('close')">
      <div class="score-dialog">
        <!-- 头部 -->
        <div class="dialog-header">
          <span class="dialog-title">知识图谱质量评分</span>
          <button class="dialog-close" @click="$emit('close')">✕</button>
        </div>

        <div class="dialog-body" v-if="scoreResult">
          <!-- ── 未完成警告横幅 ── -->
          <div v-if="isSessionIncomplete" class="incomplete-banner">
            <span class="banner-icon">⚠</span>
            <span>现阶段尚未完成头脑风暴，该知识图谱评分只作参考</span>
          </div>

          <!-- ── 发散轮指标 ── -->
          <div class="metric-section">
            <div class="section-header-row">
              <span class="section-icon">💡</span>
              <span class="section-title-text">发散轮指标</span>
              <span class="section-subtitle" v-if="scoreResult.divergence?.node_count">
                {{ scoreResult.divergence.node_count }} 个有效观点
              </span>
            </div>

            <div v-if="!scoreResult.divergence?.computable" class="not-computable">
              {{ scoreResult.divergence?.reason || '数据不足，无法计算发散轮指标' }}
            </div>

            <template v-else>
              <!-- SD -->
              <div class="metric-card">
                <div class="metric-header">
                  <span class="metric-name">全局语义离散度 (SD)</span>
                  <span :class="['metric-badge', sdStatus]">{{ sdLabel }}</span>
                </div>
                <div class="metric-value-row">
                  <span :class="['metric-value', sdStatus]">{{ formatVal(scoreResult.divergence.SD, 4) }}</span>
                  <span class="metric-range">值域 [0, 2]</span>
                </div>
                <div class="metric-hint">
                  <span v-if="(scoreResult.divergence.SD ?? 0) < 0.3" class="hint-warn">
                    ⚠ 观点高度雷同，发散不充分（&lt; 0.3）
                  </span>
                  <span v-else class="hint-ok">✓ 观点间有一定差异性</span>
                </div>
              </div>

              <!-- ACD -->
              <div class="metric-card">
                <div class="metric-header">
                  <span class="metric-name">平均链深度 (ACD)</span>
                  <span :class="['metric-badge', acdStatus]">{{ acdLabel }}</span>
                </div>
                <div class="metric-value-row">
                  <span :class="['metric-value', acdStatus]">{{ formatVal(scoreResult.divergence.ACD, 2) }}</span>
                  <span class="metric-range">讨论深度指标</span>
                </div>
                <div class="metric-hint">
                  <span v-if="(scoreResult.divergence.ACD ?? 0) < 1.5" class="hint-warn">
                    ⚠ 讨论深度偏浅（&lt; 1.5）
                  </span>
                  <span v-else class="hint-ok">✓ 讨论深度可接受（≥ 1.5）</span>
                </div>
              </div>
            </template>
          </div>

          <!-- ── 标准轮指标 ── -->
          <div class="metric-section">
            <div class="section-header-row">
              <span class="section-icon">🎯</span>
              <span class="section-title-text">标准轮指标</span>
              <span class="section-subtitle" v-if="scoreResult.convergence?.node_count">
                {{ scoreResult.convergence.node_count }} 个已评估节点
              </span>
            </div>

            <div v-if="!scoreResult.convergence?.computable" class="not-computable">
              {{ scoreResult.convergence?.reason || '数据不足，无法计算标准轮指标' }}
            </div>

            <template v-else>
              <!-- DC：动态遍历所有维度（不含 overall） -->
              <div
                v-for="(dcVal, dimKey) in convergenceDimDC"
                :key="dimKey"
                class="metric-card"
              >
                <div class="metric-header">
                  <span class="metric-name">
                    {{ dimensionLabel(dimKey) }} 争议系数
                  </span>
                  <span class="metric-detail">DC</span>
                </div>
                <div class="metric-value-row">
                  <span class="metric-value">{{ formatVal(dcVal, 4) }}</span>
                  <span class="metric-range">值域 [0, 4]</span>
                </div>
              </div>

              <!-- Overall DC -->
              <div v-if="scoreResult.convergence.DC?.overall !== undefined" class="metric-card overall-dc">
                <div class="metric-header">
                  <span class="metric-name">总体争议系数</span>
                  <span class="metric-detail">Overall DC</span>
                </div>
                <div class="metric-value-row">
                  <span class="metric-value highlight">{{ formatVal(scoreResult.convergence.DC.overall, 4) }}</span>
                  <span class="metric-range">各维度 DC 最大值</span>
                </div>
              </div>
            </template>
          </div>
        </div>

        <div class="dialog-footer">
          <button class="footer-btn" @click="$emit('close')">关闭</button>
        </div>
      </div>
    </div>
  </Transition>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  visible: { type: Boolean, default: false },
  scoreResult: { type: Object, default: null },
  sessionPhase: { type: String, default: 'idle' },
  sessionStatus: { type: String, default: 'idle' },
})

defineEmits(['close'])

// 判断会话是否未完成（非 done 状态）
const isSessionIncomplete = computed(() => {
  return props.sessionStatus !== 'done' && props.sessionPhase !== 'done'
})

// 标准轮 DC 维度（不含 overall）
const convergenceDimDC = computed(() => {
  const dc = props.scoreResult?.convergence?.DC
  if (!dc) return {}
  const result = {}
  for (const [key, val] of Object.entries(dc)) {
    if (key !== 'overall') result[key] = val
  }
  return result
})

function formatVal(v, digits = 2) {
  if (v == null) return '—'
  return Number(v).toFixed(digits)
}

function formatPct(v) {
  if (v == null) return '—'
  return (v * 100).toFixed(1) + '%'
}

const sdStatus = computed(() => {
  const sd = props.scoreResult?.divergence?.SD
  if (sd == null) return 'neutral'
  return sd < 0.3 ? 'bad-low' : 'good'
})
const sdLabel = computed(() => sdStatus.value === 'bad-low' ? '过低' : '正常')

const acdStatus = computed(() => {
  const acd = props.scoreResult?.divergence?.ACD
  if (acd == null || acd <= 0) return 'neutral'
  return acd < 1.5 ? 'bad-low' : 'good'
})
const acdLabel = computed(() => {
  const s = acdStatus.value
  if (s === 'neutral') return '无法计算'
  if (s === 'bad-low') return '偏浅'
  return '正常'
})

function dimensionLabel(dimension) {
  const labels = {
    novelty: '新颖性',
    impact: '影响力',
    feasibility: '可行性',
    reuse: '复用性'
  }
  return labels[dimension] || dimension
}
</script>

<style scoped>
.score-dialog-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}

.score-dialog {
  background: #ffffff;
  border-radius: 12px;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.25);
  width: 640px;
  max-height: 85vh;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.dialog-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 18px 24px;
  border-bottom: 1px solid #e2e6ec;
  background: #f7f8fa;
  flex-shrink: 0;
}

.dialog-title {
  font-size: 15px;
  font-weight: 700;
  color: #1a202c;
  letter-spacing: 0.5px;
}

.dialog-close {
  background: none;
  border: none;
  color: #8896ab;
  cursor: pointer;
  font-size: 18px;
  padding: 0;
  width: 28px;
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  transition: all 0.15s;
}

.dialog-close:hover { background: #e2e6ec; color: #1a202c; }

.dialog-body {
  flex: 1;
  overflow-y: auto;
  padding: 20px 24px;
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.metric-section { display: flex; flex-direction: column; gap: 12px; }

.section-header-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-bottom: 8px;
  border-bottom: 1px solid #e2e6ec;
}

.section-icon { font-size: 16px; }
.section-title-text { font-size: 13px; font-weight: 700; color: #1a202c; letter-spacing: 0.5px; }
.section-subtitle { font-size: 11px; color: #8896ab; margin-left: auto; }

.not-computable {
  padding: 12px 14px;
  background: #fef9c3;
  border: 1px solid #fde047;
  border-radius: 6px;
  font-size: 12px;
  color: #713f12;
  line-height: 1.6;
}

.metric-card {
  background: #f7f8fa;
  border: 1px solid #e2e6ec;
  border-radius: 8px;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.metric-header { display: flex; align-items: center; justify-content: space-between; }
.metric-name { font-size: 12px; font-weight: 600; color: #1a202c; }

.metric-badge {
  font-size: 10px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 4px;
  letter-spacing: 0.3px;
}

.metric-badge.good, .metric-badge.excellent { background: #d1fae5; color: #065f46; }
.metric-badge.bad-low, .metric-badge.bad-high, .metric-badge.bad-zero { background: #fee2e2; color: #7f1d1d; }
.metric-badge.neutral { background: #e2e6ec; color: #5a6577; }

.metric-value-row { display: flex; align-items: baseline; gap: 12px; }

.metric-value { font-size: 22px; font-weight: 800; font-family: 'Courier New', monospace; }
.metric-value.good, .metric-value.excellent { color: #059669; }
.metric-value.bad-low, .metric-value.bad-high, .metric-value.bad-zero { color: #dc2626; }
.metric-value.neutral { color: #5a6577; }

.metric-range, .metric-detail { font-size: 11px; color: #8896ab; }
.metric-hint { font-size: 11px; line-height: 1.5; }
.hint-ok { color: #065f46; }
.hint-warn { color: #92400e; }

.metric-value.highlight { color: #4f9cf9; }

.overall-dc {
  border-color: #93c5fd;
  background: #eff6ff;
}

/* 未完成警告横幅 */
.incomplete-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  background: #fef3c7;
  border: 1px solid #fcd34d;
  border-radius: 8px;
  font-size: 12px;
  color: #92400e;
  line-height: 1.5;
}
.banner-icon {
  font-size: 14px;
  flex-shrink: 0;
}

.dialog-footer {
  display: flex;
  justify-content: flex-end;
  padding: 14px 24px;
  border-top: 1px solid #e2e6ec;
  background: #f7f8fa;
  flex-shrink: 0;
}

.footer-btn {
  background: linear-gradient(135deg, #60a5fa, #3b82f6);
  color: #ffffff;
  border: 1px solid #93c5fd;
  border-radius: 6px;
  padding: 6px 20px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.15s;
}

.footer-btn:hover { background: linear-gradient(135deg, #93c5fd, #60a5fa); }

.fade-overlay-enter-active, .fade-overlay-leave-active { transition: opacity 0.2s ease; }
.fade-overlay-enter-from, .fade-overlay-leave-to { opacity: 0; }
</style>
