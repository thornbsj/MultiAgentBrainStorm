import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  timeout: 10000
})

// Agents API
export const agentsApi = {
  getAll: () => api.get('/agents'),
  get: (id) => api.get(`/agents/${id}`),
  getSkills: (id) => api.get(`/agents/${id}/skills`),
  update: (id, data) => api.put(`/agents/${id}`, data),
  generateCandidates: ({ topic, description = '', phase = 'div', countMin = 4, countMax = 6, evalDimensions = null }) =>
    api.post('/agents/generate-candidates', {
      topic, description, phase,
      count_min: countMin, count_max: countMax,
      eval_dimensions: evalDimensions
    }, { timeout: 60000 }),
  generateSkills: ({ agents, topic, description = '', phase = 'div', eval_dimensions = [] }) =>
    api.post('/agents/generate-skills', {
      agents, topic, description, phase, eval_dimensions
    }, { timeout: 300000 })
}

// Session API
export const sessionApi = {
  getStatus: () => api.get('/session'),
  getAgents: () => api.get('/session/agents'),
  getSessionLlmCalls: () => api.get('/session/llm-calls'),
  start: (config) => api.post('/session/start', config),
  reset: () => api.post('/session/reset'),
  control: (action, targetPhase = null) => api.post('/session/control', { action, target_phase: targetPhase }),
  confirmTopics: (sessionId, topics, convGuidance = '') =>
    api.post('/session/confirm-topics', { session_id: sessionId, topics, conv_guidance: convGuidance }),
  step: (sessionId, autoMode = null, strategyConfig = null) => {
      const payload = { session_id: sessionId, auto_mode: autoMode }
      if (strategyConfig) {
        if (strategyConfig.diverge_max_original !== undefined) payload.diverge_max_original = strategyConfig.diverge_max_original
        if (strategyConfig.diverge_max_derivative !== undefined) payload.diverge_max_derivative = strategyConfig.diverge_max_derivative
        if (strategyConfig.deep_cultivate_max_derivative !== undefined) payload.deep_cultivate_max_derivative = strategyConfig.deep_cultivate_max_derivative
        if (strategyConfig.deep_cultivate_max_original !== undefined) payload.deep_cultivate_max_original = strategyConfig.deep_cultivate_max_original
      }
      return api.post('/session/step', payload)
    },
  generateDescription: (topic) =>
    api.post('/session/generate-description', { topic }, { timeout: 60000 }),
  generateWarmStart: (topic, topicDescription = '') =>
    api.post('/session/generate-warm-start', { topic, topic_description: topicDescription }, { timeout: 60000 })
}

// Config & Graph API（只读数据查询）
export const configApi = {
  getGraph: () => api.get('/config/graph'),
  scoreGraph: () => api.post('/config/graph/score', {}, { timeout: 60000 }),
  getActionLogs: (limit = 100) => api.get(`/config/logs/actions?limit=${limit}`),
  getRejectedLogs: (limit = 100) => api.get(`/config/logs/rejected?limit=${limit}`),
  getLlmLogs: (limit = 50, caller = '') => api.get('/config/logs/llm', { params: { limit, caller } }),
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
  reset: () => api.delete('/config/eval-dimensions'),
  generate: (topic, topicDescription = '') =>
    api.post('/config/eval-dimensions/generate', { topic, topic_description: topicDescription }, { timeout: 60000 })
}
