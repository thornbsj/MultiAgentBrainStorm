## 技能：设计一致性评估

**领域**：Roguelike 核心设计原则、AI 介入对玩法循环的影响  
**目标受众**：需判断节点是否符合品类本质的设计决策者

**核心原则**：
1. AI不可绕过死亡惩罚。
2. 每局应提供不可完全预测的体验。AI 若降低变数则违规。
3. 玩家决策应主导结局，纯随机生成不可控则扣分。
4. 跨局成长不应稀释单局风险回报感。
5. 由机制互动自然产生故事，AI 强加叙事则破坏本质。

**评估维度清单**：
在评估节点时，请从以下维度进行思考：
1. **环节定位**：该节点涉及游戏的哪个环节？
2. **原则对照**：对照5条核心原则，该节点是冲突/中立/增强？
3. **冲突分级**：
   - 致命 → 舍弃
   - 可缓解 → 记录补充条件
   - 增强 → 高设计价值

**外部链接**：
- Berlin Interpretation (Roguelike canon): https://web.archive.org/web/20110629035412/http://www.roguebasin.com/index.php?title=Berlin_Interpretation
- Roguelike Celebration talks on design: https://roguelike.club