<template>
  <div v-if="visible" class="modal-overlay modal-overlay-top" @click.self="$emit('close')">
    <div class="modal-content text-modal">
      <div class="modal-header">
        <h3>热启动 - 思维锚点</h3>
        <button class="modal-close" @click="$emit('close')">&#215;</button>
      </div>
      <div class="modal-body">
        <p class="modal-hint">当发散轮刚开始、没有历史发言时，这些思维锚点将作为「基准样例」提供给Agent以避免冷启动。锚点本身不会进入知识图谱。</p>
        <textarea
          :value="modelValue"
          @input="$emit('update:modelValue', $event.target.value)"
          class="modal-textarea"
          placeholder="输入预设的思维锚点，帮助Agent快速进入讨论状态……&#10;例如：&#10;• 可以从个性化学习路径的角度思考&#10;• AI教师与人类教师的分工协作是一个有趣的方向&#10;• 注意教育公平性和数字鸿沟问题"
          rows="6"
        ></textarea>
      </div>
      <div class="modal-footer">
        <button
          class="btn btn-auto-gen"
          :disabled="genLoading || !topic.trim()"
          @click="handleGenWarmStart"
        >
          <span v-if="genLoading" class="spinner"></span>
          {{ genLoading ? '生成中...' : '自动生成' }}
        </button>
        <button class="btn btn-ghost" @click="$emit('update:modelValue', ''); $emit('close')">清空</button>
        <button class="btn btn-primary" @click="$emit('close')">确定</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { sessionApi } from '../api/index.js'

const props = defineProps({
  visible: Boolean,
  topic: { type: String, default: '' },
  topicDescription: { type: String, default: '' },
  modelValue: { type: String, default: '' }
})

const emit = defineEmits(['close', 'update:modelValue'])

const genLoading = ref(false)

async function handleGenWarmStart() {
  if (!props.topic.trim()) return
  if (props.modelValue.trim() && !genLoading.value) {
    if (!confirm('将覆盖当前内容，是否继续？')) return
  }
  genLoading.value = true
  try {
    const resp = await sessionApi.generateWarmStart(props.topic, props.topicDescription)
    emit('update:modelValue', resp.data.warm_start_anchors || '')
  } catch (e) {
    const detail = e.response?.data?.detail || e.message || '生成失败'
    alert('自动生成热启动锚点失败：' + detail + '\n\n你可以手动填写或点击「自动生成」重试。')
  } finally {
    genLoading.value = false
  }
}
</script>

<style scoped>
.modal-overlay {
  position: fixed;
  top: 0; left: 0; right: 0; bottom: 0;
  background: rgba(0, 0, 0, 0.35);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
}
.modal-overlay-top {
  z-index: 1010;
}

.modal-content {
  background: #ffffff;
  border-radius: 8px;
  max-width: 600px;
  width: 90%;
  max-height: 80vh;
  display: flex;
  flex-direction: column;
  box-shadow: 0 4px 20px rgba(0, 0, 0, 0.15);
}

.text-modal {
  max-width: 520px;
}
.text-modal .modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 20px;
  border-bottom: 1px solid #e2e6ec;
}
.text-modal .modal-header h3 {
  margin: 0;
  color: #374151;
  font-size: 15px;
}
.text-modal .modal-body {
  padding: 16px 20px;
}
.text-modal .modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding: 12px 20px;
  border-top: 1px solid #e2e6ec;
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

.modal-hint {
  font-size: 11px;
  color: #5a6577;
  margin: 0 0 10px 0;
  line-height: 1.5;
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

.btn-primary {
  background: linear-gradient(135deg, #4f9cf9, #3b82f6);
  color: #ffffff;
  border-color: #93c5fd;
}
.btn-primary:hover:not(:disabled) {
  background: linear-gradient(135deg, #60a5fa, #4f9cf9);
}

.btn-ghost {
  background: transparent;
  color: #5a6577;
}
.btn-ghost:hover:not(:disabled) {
  background: #f3f4f6;
  color: #374151;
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
@keyframes spin {
  to { transform: rotate(360deg); }
}
</style>
