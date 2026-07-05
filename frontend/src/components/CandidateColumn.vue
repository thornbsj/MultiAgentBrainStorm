<template>
  <div class="gen-column">
    <div class="gen-column-title">{{ label }}（{{ selectedCount }} / {{ candidates.length }}）</div>
    <div
      v-for="(c, index) in candidates"
      :key="phase + '-' + index"
      class="candidate-item"
      :class="{
        'candidate-unchecked': !c.checked,
        'candidate-dragging': dragIndex === index
      }"
      draggable="true"
      @dragstart="onDragStart(index, $event)"
      @dragover.prevent="onDragOver(index)"
      @dragend="onDragEnd"
    >
      <input type="checkbox" v-model="c.checked" class="candidate-checkbox" />
      <div class="candidate-content">
        <template v-if="editing.index === index && editing.field === 'name'">
          <input
            v-model="c.name"
            class="candidate-edit-input"
            @blur="clearEdit"
            @keydown.enter="clearEdit"
            @keydown.esc="clearEdit"
          />
        </template>
        <template v-else>
          <span class="candidate-name" @click="startEdit(index, 'name')">{{ c.name }}</span>
        </template>
        <template v-if="editing.index === index && editing.field === 'summary'">
          <input
            v-model="c.summary"
            class="candidate-edit-input"
            @blur="clearEdit"
            @keydown.enter="clearEdit"
          />
        </template>
        <template v-else>
          <span class="candidate-summary" @click="startEdit(index, 'summary')">{{ c.summary }}</span>
        </template>
        <span v-if="phase === 'conv' && evalDimensions.length > 0" class="candidate-dims">
          <span
            v-for="dim in evalDimensions"
            :key="dim.key"
            class="dim-tag"
            :class="{ 'dim-tag-selected': (c.eval_dimension_keys || []).includes(dim.key) }"
            @click.stop="toggleDim(c, dim.key)"
          >{{ dim.label || dim.key }}</span>
        </span>
        <span v-if="phase === 'conv' && c.checked && !(c.eval_dimension_keys && c.eval_dimension_keys.length > 0)" class="dim-warning">
          必须选择至少1个维度
        </span>
      </div>
      <button class="candidate-delete" title="删除" @click="removeCandidate(index)">×</button>
    </div>
    <button class="btn-add-candidate" @click="addCandidate">+ 手动添加角色</button>
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'

const props = defineProps({
  phase: { type: String, required: true },
  candidates: { type: Array, required: true },
  label: { type: String, required: true },
  evalDimensions: { type: Array, default: () => [] }
})

const emit = defineEmits(['update:candidates', 'reorder'])

const editing = ref({ index: null, field: null })
const dragIndex = ref(-1)

const selectedCount = computed(() => props.candidates.filter(c => c.checked).length)

function startEdit(index, field) {
  editing.value = { index, field }
}

function clearEdit() {
  editing.value = { index: null, field: null }
}

function removeCandidate(index) {
  const newList = [...props.candidates]
  newList.splice(index, 1)
  emit('update:candidates', newList)
}

function addCandidate() {
  emit('update:candidates', [
    ...props.candidates,
    { name: '新角色', summary: '请编辑简介...', checked: true, eval_dimension_keys: [] }
  ])
}

function toggleDim(candidate, key) {
  if (!candidate.eval_dimension_keys) {
    candidate.eval_dimension_keys = []
  }
  const idx = candidate.eval_dimension_keys.indexOf(key)
  if (idx >= 0) {
    candidate.eval_dimension_keys.splice(idx, 1)
  } else {
    candidate.eval_dimension_keys.push(key)
  }
}

function onDragStart(index, event) {
  dragIndex.value = index
  event.dataTransfer.effectAllowed = 'move'
}

function onDragOver(index) {
  if (dragIndex.value === -1) return
  if (dragIndex.value === index) return
  emit('reorder', { from: dragIndex.value, to: index })
  dragIndex.value = index
}

function onDragEnd() {
  dragIndex.value = -1
}
</script>

<style scoped>
.gen-column {
  background: #f9fafb;
  border: 1px solid #e2e6ec;
  border-radius: 8px;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.gen-column-title {
  font-size: 13px;
  font-weight: 600;
  color: #374151;
  padding: 4px 6px;
  border-bottom: 1px solid #e2e6ec;
  margin-bottom: 4px;
}

.candidate-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 8px 10px;
  background: white;
  border: 1px solid #e2e6ec;
  border-radius: 6px;
  cursor: grab;
  transition: all 0.15s;
}
.candidate-item:hover { border-color: #4f9cf9; }
.candidate-item.candidate-unchecked { opacity: 0.55; }
.candidate-item.candidate-dragging { opacity: 0.4; border-color: #4f9cf9; }

.candidate-checkbox {
  margin-top: 3px;
  accent-color: #4f9cf9;
  cursor: pointer;
}

.candidate-content {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.candidate-name {
  font-size: 14px;
  font-weight: 500;
  color: #1a202c;
  cursor: text;
  padding: 1px 4px;
  border-radius: 3px;
}
.candidate-name:hover { background: #eff6ff; }

.candidate-summary {
  font-size: 12px;
  color: #5a6577;
  line-height: 1.4;
  cursor: text;
  padding: 1px 4px;
  border-radius: 3px;
}
.candidate-summary:hover { background: #eff6ff; }

.candidate-edit-input {
  width: 100%;
  background: white;
  border: 1px solid #4f9cf9;
  border-radius: 3px;
  padding: 3px 6px;
  font-size: 13px;
  color: #1a202c;
  outline: none;
}

.candidate-delete {
  background: transparent;
  border: none;
  color: #c9cdd6;
  font-size: 16px;
  cursor: pointer;
  padding: 0;
  width: 22px;
  height: 22px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 3px;
}
.candidate-delete:hover { background: rgba(255, 77, 79, 0.15); color: #ff4d4f; }

.btn-add-candidate {
  margin-top: 4px;
  background: transparent;
  border: 1px dashed #c9cdd6;
  border-radius: 6px;
  padding: 6px 10px;
  font-size: 12px;
  color: #5a6577;
  cursor: pointer;
  transition: all 0.15s;
}
.btn-add-candidate:hover { border-color: #4f9cf9; color: #4f9cf9; background: #eff6ff; }

.candidate-dims {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 4px;
}

.dim-tag {
  display: inline-block;
  font-size: 11px;
  color: #8896ab;
  background: #f3f4f6;
  border: 1px solid #e2e6ec;
  border-radius: 3px;
  padding: 1px 6px;
  line-height: 1.4;
  cursor: pointer;
  transition: all 0.15s;
  user-select: none;
}
.dim-tag:hover { border-color: #4f9cf9; color: #4f9cf9; }
.dim-tag-selected {
  color: #4f9cf9;
  background: #eff6ff;
  border-color: #c9e4ff;
}

.dim-warning {
  font-size: 11px;
  color: #ff4d4f;
  margin-top: 2px;
}
</style>
