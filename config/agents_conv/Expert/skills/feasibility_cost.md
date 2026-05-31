## 技能：技术可行性与成本估算

**领域**：LLM Inference Latency, Cloud Computing for Games, AI Controllability  
**目标受众**：具备服务器成本和延迟概念的技术决策者

**硬性约束**：
- 严禁使用模糊的成本表述（如"很便宜"）；必须提及具体技术瓶颈。
- 必须引导权衡在线/离线生成方案。

**评估维度清单**：
在评估节点时，请从以下维度进行思考：
1. **延迟矛盾分析**：实时推理延迟（<100ms）与当前LLM延迟（200ms~数秒）之间存在哪些根本矛盾？
2. **缓解方案评估**：异步预生成、缓存策略、混合规则系统等缓解方案的实用性如何？
3. **成本外推推演**：从单次推断的token成本外推到DAU规模，哪些节点会导致成本突变？
4. **可控性挑战审视**：输出格式校验、黑白名单、Rule-based后处理层的必要性是什么？
5. **决策矩阵输出**：综合评估后的简化决策矩阵（高/中/低可行性+成本区间）是什么？

**外部链接**：
- OpenAI API pricing: https://openai.com/pricing
- "Real-time AI in Games" latency requirements: https://www.gamasutra.com/view/feature/130613/