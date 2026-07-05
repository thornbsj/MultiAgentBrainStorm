<template>
  <div class="topics-list">
    <div
      v-for="(topic, index) in modelValue"
      :key="topic.id"
      class="topic-item"
      :class="{ 'topic-item--dragging': dragIndex === index }"
      draggable="true"
      @dragstart="onDragStart(index, $event)"
      @dragover.prevent="onDragOver(index)"
      @dragend="onDragEnd"
    >
      <span class="topic-index">{{ index + 1 }}</span>

      <div class="topic-content">
        <template v-if="editingIndex === index">
          <input
            ref="editInput"
            v-model="modelValue[index].label"
            class="topic-edit-input"
            @blur="editingIndex = -1"
            @keydown.enter="editingIndex = -1"
            @keydown.esc="editingIndex = -1"
          />
        </template>
        <template v-else>
          <span class="topic-label" @click="startEdit(index)">{{ topic.label }}</span>
        </template>
        <span v-if="topic.description" class="topic-desc">{{ topic.description }}</span>
        <span v-if="topic.source_agents && topic.source_agents.length" class="topic-agents">
          来源：{{ topic.source_agents.join(', ') }}
        </span>
      </div>

      <div class="topic-actions">
        <button
          class="action-btn"
          :disabled="index === 0"
          title="上移"
          @click="moveUp(index)"
        >↑</button>
        <button
          class="action-btn"
          :disabled="index === modelValue.length - 1"
          title="下移"
          @click="moveDown(index)"
        >↓</button>
        <button
          class="action-btn action-btn--delete"
          title="删除"
          @click="removeTopic(index)"
        >✕</button>
      </div>
    </div>

    <div v-if="modelValue.length === 0" class="topics-empty">
      暂无论点
    </div>
  </div>
</template>

<script setup>
import { ref, nextTick } from 'vue'

const props = defineProps({
  modelValue: { type: Array, required: true }
})

const emit = defineEmits(['update:modelValue'])

const editingIndex = ref(-1)
const dragIndex = ref(-1)
const editInput = ref(null)

function startEdit(index) {
  editingIndex.value = index
  nextTick(() => {
    const inputs = editInput.value
    if (inputs) {
      const el = Array.isArray(inputs) ? inputs[0] : inputs
      el && el.focus()
    }
  })
}

function moveUp(index) {
  if (index <= 0) return
  const arr = [...props.modelValue]
  ;[arr[index - 1], arr[index]] = [arr[index], arr[index - 1]]
  emit('update:modelValue', arr)
}

function moveDown(index) {
  const arr = [...props.modelValue]
  if (index >= arr.length - 1) return
  ;[arr[index], arr[index + 1]] = [arr[index + 1], arr[index]]
  emit('update:modelValue', arr)
}

function removeTopic(index) {
  const arr = [...props.modelValue]
  arr.splice(index, 1)
  emit('update:modelValue', arr)
}

function onDragStart(index, event) {
  dragIndex.value = index
  event.dataTransfer.effectAllowed = 'move'
}

function onDragOver(index) {
  if (dragIndex.value === -1 || dragIndex.value === index) return
  const arr = [...props.modelValue]
  const dragged = arr.splice(dragIndex.value, 1)[0]
  arr.splice(index, 0, dragged)
  dragIndex.value = index
  emit('update:modelValue', arr)
}

function onDragEnd() {
  dragIndex.value = -1
}
</script>

<style scoped>
.topics-list {
  flex: 1;
  overflow-y: auto;
  padding: 0 24px;
  margin-bottom: 16px;
  max-height: 50vh;
}

.topic-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid transparent;
  margin-bottom: 6px;
  background: #edf0f4;
  cursor: grab;
  transition: all 0.15s;
}
.topic-item:hover {
  background: #e5e7eb;
  border-color: #e2e6ec;
}
.topic-item--dragging {
  opacity: 0.5;
  border-color: #4f9cf9;
}

.topic-index {
  flex-shrink: 0;
  width: 24px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #e2e6ec;
  border-radius: 50%;
  font-size: 12px;
  font-weight: 600;
  color: #5a6577;
  margin-top: 2px;
}

.topic-content {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.topic-label {
  font-size: 14px;
  color: #1a202c;
  cursor: text;
  padding: 2px 4px;
  border-radius: 4px;
  transition: background 0.15s;
  word-break: break-word;
}
.topic-label:hover { background: #dde1e8; }

.topic-edit-input {
  width: 100%;
  background: #ffffff;
  border: 1px solid #4f9cf9;
  border-radius: 4px;
  padding: 4px 8px;
  color: #1a202c;
  font-size: 14px;
  outline: none;
}

.topic-desc {
  font-size: 12px;
  color: #8896ab;
  line-height: 1.4;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.topic-agents {
  font-size: 11px;
  color: #c9cdd6;
}

.topic-actions {
  display: flex;
  gap: 4px;
  flex-shrink: 0;
  margin-top: 2px;
}

.action-btn {
  width: 26px;
  height: 26px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: 1px solid #e2e6ec;
  border-radius: 4px;
  color: #8896ab;
  font-size: 13px;
  cursor: pointer;
  transition: all 0.15s;
}
.action-btn:hover:not(:disabled) {
  background: #dde1e8;
  color: #1a202c;
  border-color: #c9cdd6;
}
.action-btn:disabled {
  opacity: 0.3;
  cursor: not-allowed;
}
.action-btn--delete:hover:not(:disabled) {
  background: rgba(255, 77, 79, 0.15);
  color: #ff4d4f;
  border-color: rgba(255, 77, 79, 0.3);
}

.topics-empty {
  text-align: center;
  color: #c9cdd6;
  font-size: 14px;
  padding: 32px 0;
}
</style>
