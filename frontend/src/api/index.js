import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  timeout: 10000
})

// Agents API（只读）
export const agentsApi = {
  getAll: () => api.get('/agents'),
  get: (id) => api.get(`/agents/${id}`),
  getSkills: (id) => api.get(`/agents/${id}/skills`)
}

// Session API
export const sessionApi = {
  getStatus: () => api.get('/session'),
  start: (config) => api.post('/session/start', config),
  reset: () => api.post('/session/reset'),
  control: (action, targetPhase = null) => api.post('/session/control', { action, target_phase: targetPhase }),
  confirmTopics: (sessionId, topics, convGuidance = '') =>
    api.post('/session/confirm-topics', { session_id: sessionId, topics, conv_guidance: convGuidance }),
  step: (sessionId, autoMode = null) => api.post('/session/step', { session_id: sessionId, auto_mode: autoMode })
}

// Config & Graph API（只读数据查询）
export const configApi = {
  getGraph: () => api.get('/config/graph'),
  getActionLogs: (limit = 100) => api.get(`/config/logs/actions?limit=${limit}`),
  getRejectedLogs: (limit = 100) => api.get(`/config/logs/rejected?limit=${limit}`),
  getLlmLogs: (limit = 50, caller = '') => api.get('/config/logs/llm', { params: { limit, caller } }),
  getVerdicts: () => api.get('/config/verdicts'),
  importGraph: async (file) => {
    const formData = new FormData()
    formData.append('file', file)
    const resp = await fetch('/api/config/graph/import', {
      method: 'POST',
      body: formData,
    })
    if (!resp.ok) {
      const err = await resp.json()
      throw new Error(err.detail || '导入失败')
    }
    return resp.json()
  }
}

// Snapshot API
export const snapshotApi = {
  save: (sessionId, snapshotName = '') => 
    api.post('/session/snapshot/save', { session_id: sessionId, snapshot_name: snapshotName }),
  load: (sessionId, snapshotName) => 
    api.post('/session/snapshot/load', { session_id: sessionId, snapshot_name: snapshotName }),
  resume: (sessionId, snapshotName) => 
    api.post('/session/snapshot/resume', { session_id: sessionId, snapshot_name: snapshotName }),
  list: (sessionId = '') => 
    api.get('/session/snapshot/list', { params: { session_id: sessionId } }),
  delete: (sessionId, snapshotName) => 
    api.delete('/session/snapshot/delete', { params: { session_id: sessionId, snapshot_name: snapshotName } })
}

// 评分维度配置 API（持久化默认维度）
export const dimensionApi = {
  get: () => api.get('/config/eval-dimensions'),
  save: (dimensions) => api.put('/config/eval-dimensions', { dimensions }),
  reset: () => api.delete('/config/eval-dimensions')
}
