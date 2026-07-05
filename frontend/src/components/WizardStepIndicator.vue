<template>
  <div class="step-indicator">
    <div
      v-for="(step, i) in steps"
      :key="i"
      class="step-item"
      :class="{
        'step-active': currentStep === i,
        'step-done': currentStep > i,
        'step-pending': currentStep < i
      }"
    >
      <span class="step-dot">
        <span v-if="currentStep > i">&#10003;</span>
        <span v-else-if="currentStep === i" class="spinner-dot"></span>
        <span v-else>{{ i + 1 }}</span>
      </span>
      <span class="step-label-text">{{ step }}</span>
      <span v-if="i < steps.length - 1" class="step-arrow">&rarr;</span>
    </div>
  </div>
</template>

<script setup>
defineProps({
  steps: { type: Array, required: true },
  currentStep: { type: Number, required: true }
})
</script>

<style scoped>
.step-indicator {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  padding: 12px 20px;
  border-bottom: 1px solid #e2e6ec;
  background: #f9fafb;
}
.step-item {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
}
.step-dot {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 10px;
  font-weight: 600;
  flex-shrink: 0;
}
.step-active .step-dot { background: #4f9cf9; color: #fff; }
.step-done .step-dot { background: #10b981; color: #fff; }
.step-pending .step-dot { background: #e2e6ec; color: #8896ab; }
.step-active .step-label-text { color: #4f9cf9; font-weight: 600; }
.step-done .step-label-text { color: #10b981; }
.step-pending .step-label-text { color: #8896ab; }
.step-label-text { font-size: 11px; white-space: nowrap; }
.step-arrow { color: #c4cdd5; margin: 0 2px; font-size: 14px; }
.spinner-dot {
  width: 10px;
  height: 10px;
  border: 2px solid rgba(255,255,255,0.3);
  border-top-color: #fff;
  border-radius: 50%;
  animation: spin 0.6s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }
</style>
