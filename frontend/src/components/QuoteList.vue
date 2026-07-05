<template>
  <div v-if="quotes && quotes.length > 0" class="info-section">
    <div class="section-label">{{ title }} ({{ quotes.length }})</div>
    <div v-for="(quote, index) in quotes" :key="index" class="quote-item">
      <div class="quote-header">
        <span class="quote-agent">{{ quote.agent_id }}</span>
        <span class="quote-turn" v-if="quote.turn_id">{{ quote.turn_id }}</span>
      </div>
      <div class="quote-content">{{ quote.quote }}</div>
    </div>
  </div>
</template>

<script setup>
defineProps({
  title: { type: String, required: true },
  quotes: { type: Array, default: () => [] }
})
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

.quote-item {
  margin-bottom: 12px;
  padding: 10px;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 6px;
}
.quote-item:last-child { margin-bottom: 0; }

.quote-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 6px;
}

.quote-agent {
  font-size: 11px;
  font-weight: 600;
  color: #4f9cf9;
}

.quote-turn {
  font-size: 10px;
  color: #8896ab;
  background: #edf0f4;
  padding: 2px 6px;
  border-radius: 3px;
}

.quote-content {
  font-size: 11px;
  color: #5a6577;
  line-height: 1.6;
  white-space: pre-wrap;
}
</style>
