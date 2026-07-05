<template>
  <div v-if="evalScores && Object.keys(evalScores).length > 0" class="info-section">
    <div class="section-label">评估分数</div>

    <div v-if="evalScores.overall !== undefined" class="info-row">
      <span class="info-label">总体评分</span>
      <span class="info-value score-highlight">{{ evalScores.overall }}</span>
    </div>

    <div v-if="evalScores.dimension_averages" class="dimension-scores">
      <div
        v-for="(score, dimension) in evalScores.dimension_averages"
        :key="dimension"
        class="info-row"
      >
        <span class="info-label">{{ dimensionLabel(dimension) }}</span>
        <span class="info-value score">
          {{ score }}
          <span v-if="evalScores.dimension_min_max && evalScores.dimension_min_max[dimension]" class="min-max-info">
            (min: {{ evalScores.dimension_min_max[dimension].min }}, max: {{ evalScores.dimension_min_max[dimension].max }})
          </span>
        </span>
      </div>
    </div>

    <!-- 每个Agent的评分 -->
    <div v-if="evalScores.per_agent" class="per-agent-section">
      <div class="subsection-label">各Agent评分</div>
      <div v-for="(agentScores, agentId) in evalScores.per_agent" :key="agentId" class="agent-scores">
        <div class="agent-label">{{ agentId }}</div>
        <div
          v-for="(scoreData, dimension) in agentScores"
          :key="dimension"
          class="agent-score-row"
        >
          <span class="agent-score-dimension">{{ dimensionLabel(dimension) }}</span>
          <span class="agent-score-value">{{ scoreData.score }}</span>
          <span v-if="scoreData.comment" class="agent-score-comment" :title="scoreData.comment">
            {{ scoreData.comment }}
          </span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
defineProps({
  evalScores: {
    type: Object,
    default: null
  }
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
.info-section {
  margin-bottom: 20px;
  padding-bottom: 16px;
  border-bottom: 1px solid #e2e6ec;
}
.info-section:last-child { border-bottom: none; }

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

.info-value.score {
  font-weight: 600;
  color: #52c41a;
}

.info-value.score-highlight {
  font-size: 18px;
  font-weight: 700;
  color: #4f9cf9;
}

.min-max-info {
  font-size: 11px;
  font-weight: 400;
  color: #8896ab;
  margin-left: 4px;
}

.per-agent-section { margin-top: 12px; }

.agent-scores {
  margin-bottom: 12px;
  padding: 8px;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 6px;
}

.agent-label {
  font-size: 11px;
  font-weight: 600;
  color: #4f9cf9;
  margin-bottom: 6px;
}

.agent-score-row {
  display: flex;
  align-items: center;
  padding: 4px 0;
  gap: 8px;
  font-size: 11px;
}

.agent-score-dimension {
  color: #8896ab;
  min-width: 60px;
}

.agent-score-value {
  color: #52c41a;
  font-weight: 600;
  min-width: 30px;
}

.agent-score-comment {
  flex: 1;
  color: #5a6577;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: help;
}
</style>
