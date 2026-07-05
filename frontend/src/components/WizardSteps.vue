<template>
  <!-- Step 0: 主题描述 -->
  <div v-if="autoStep === 0" class="auto-step">
    <p class="auto-step-hint">自动生成主题描述，你可以编辑后确认：</p>
    <textarea
      :value="topicDescription"
      @input="$emit('update:topicDescription', $event.target.value)"
      class="modal-textarea"
      rows="6"
      :placeholder="genLoading ? '生成中...' : '点击「自动生成」按钮或手动输入'"
    ></textarea>
    <div class="auto-step-actions">
      <button
        class="btn btn-auto-gen"
        :disabled="genLoading"
        @click="$emit('generate')"
      >
        <span v-if="genLoading" class="spinner"></span>
        {{ genLoading ? '生成中...' : '自动生成' }}
      </button>
    </div>
  </div>

  <!-- Step 1: 评分标准 -->
  <div v-if="autoStep === 1" class="auto-step">
    <p class="auto-step-hint">自动生成评分维度，你可以编辑后确认：</p>
    <div v-if="dimensions.length > 0" class="auto-dim-list">
      <div v-for="(dim, i) in dimensions" :key="i" class="auto-dim-item">
        <span class="dim-key-tag">{{ dim.key }}</span>
        <span class="dim-label-tag">{{ dim.label }}</span>
        <span class="dim-thresh-tag">阈值: {{ dim.threshold }}</span>
        <span class="dim-desc-tag">{{ dim.description }}</span>
      </div>
    </div>
    <div v-else class="auto-dim-empty">暂无维度，点击「自动生成」或打开评分维度面板配置</div>
    <div class="auto-step-actions">
      <button
        class="btn btn-auto-gen"
        :disabled="dimsLoading"
        @click="$emit('generate-dims')"
      >
        <span v-if="dimsLoading" class="spinner"></span>
        {{ dimsLoading ? '生成中...' : '自动生成' }}
      </button>
      <button class="btn btn-ghost" @click="$emit('open-dimension-config')">手动配置</button>
    </div>
  </div>

  <!-- Step 2: 生成 Agent -->
  <div v-if="autoStep === 2" class="auto-step">
    <p class="auto-step-hint">根据主题和描述智能生成 Agent 角色：</p>
    <div class="auto-step-actions">
      <button class="btn btn-auto-gen" @click="$emit('gen-agents')">
        生成 Agent
      </button>
    </div>
  </div>

  <!-- Step 3: 确认开始 -->
  <div v-if="autoStep === 3" class="auto-step">
    <div class="auto-ready">
      <p class="auto-ready-title">Agent 已生成完毕！</p>
      <p class="auto-ready-hint">你可以在正式开始前手动添加热启动锚点。</p>
      <p class="auto-ready-hint">Auto 模式不会自动生成热启动锚点。</p>
    </div>
    <div class="auto-step-actions">
      <button class="btn btn-ghost" @click="$emit('open-warm-start')">添加热启动</button>
      <button class="btn btn-success" @click="$emit('start')">开始头脑风暴</button>
    </div>
  </div>
</template>

<script setup>
defineProps({
  autoStep: { type: Number, required: true },
  topicDescription: { type: String, default: '' },
  genLoading: { type: Boolean, default: false },
  dimensions: { type: Array, default: () => [] },
  dimsLoading: { type: Boolean, default: false }
})

defineEmits([
  'update:topicDescription',
  'generate',
  'generate-dims',
  'open-dimension-config',
  'gen-agents',
  'open-warm-start',
  'start'
])
</script>

<style scoped>
.auto-step { padding: 8px 0; }
.auto-step-hint {
  font-size: 12px;
  color: #5a6577;
  margin: 0 0 10px;
}
.auto-step-actions {
  display: flex;
  gap: 8px;
  margin-top: 10px;
}

.modal-textarea {
  width: 100%;
  background: #ffffff;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  padding: 10px 12px;
  color: #1a202c;
  font-size: 13px;
  outline: none;
  resize: vertical;
  min-height: 100px;
  line-height: 1.6;
  font-family: inherit;
  transition: border-color 0.2s;
  box-sizing: border-box;
}
.modal-textarea:focus { border-color: #4f9cf9; }
.modal-textarea::placeholder { color: #8896ab; }

.auto-dim-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 200px;
  overflow-y: auto;
}
.auto-dim-item {
  display: flex;
  align-items: center;
  gap: 6px;
  background: #f7f8fa;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  padding: 6px 10px;
  font-size: 11px;
}
.dim-key-tag {
  background: #e0e7ff;
  color: #4338ca;
  padding: 1px 6px;
  border-radius: 3px;
  font-family: monospace;
  font-size: 10px;
  flex-shrink: 0;
}
.dim-label-tag { font-weight: 600; color: #374151; flex-shrink: 0; }
.dim-thresh-tag { color: #8896ab; font-size: 10px; flex-shrink: 0; }
.dim-desc-tag {
  color: #5a6577;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.auto-dim-empty {
  text-align: center;
  color: #8896ab;
  padding: 20px;
  font-size: 12px;
}

.auto-ready { text-align: center; padding: 20px 0; }
.auto-ready-title {
  font-size: 16px;
  font-weight: 600;
  color: #10b981;
  margin: 0 0 8px;
}
.auto-ready-hint {
  font-size: 12px;
  color: #5a6577;
  margin: 2px 0;
}

.btn {
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  padding: 5px 12px;
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
  white-space: nowrap;
}
.btn:disabled { opacity: 0.5; cursor: not-allowed; }

.btn-ghost { background: transparent; color: #5a6577; }
.btn-ghost:hover:not(:disabled) { background: #f3f4f6; color: #374151; }

.btn-success {
  background: linear-gradient(135deg, #10b981, #059669);
  color: #ffffff;
  border-color: #6ee7b7;
}
.btn-success:hover:not(:disabled) {
  background: linear-gradient(135deg, #34d399, #10b981);
}

.btn-auto-gen {
  background: linear-gradient(135deg, #a78bfa, #8b5cf6);
  color: #ffffff;
  border: 1px solid #c4b5fd;
  border-radius: 4px;
  padding: 5px 12px;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
  white-space: nowrap;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.btn-auto-gen:hover:not(:disabled) {
  background: linear-gradient(135deg, #c4b5fd, #a78bfa);
}

.spinner {
  display: inline-block;
  width: 12px;
  height: 12px;
  border: 2px solid rgba(255,255,255,0.3);
  border-top-color: #fff;
  border-radius: 50%;
  animation: spin 0.6s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }
</style>
