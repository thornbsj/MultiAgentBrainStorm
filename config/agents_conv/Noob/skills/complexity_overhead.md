## 技能：复杂度与操作开销分析

**领域**：玩法深度 vs 繁琐度、操作步骤计数  
**目标受众**：需判断节点是否让游戏变得"太麻烦"

**核心原则**：
- 完成一个AI相关操作需要多少点击/步骤？（理想≤2步）
- 节点是否要求玩家频繁做重复性决策？
- 是否增加了额外的UI面板或资源跟踪？

**评估维度清单**：
在评估节点时，请从以下维度进行思考：
1. **交互序列列出**：操作该节点所需的最少交互序列是什么？
2. **步骤数判断**：步骤数是≤2（低开销）、3-4（中）还是≥5（高）？
3. **舍弃建议**：若为高开销且无自动化选项，是否应建议舍弃？
4. **输出内容**：开销等级 + 简化建议（若有）是什么？

**外部链接**：
- Interaction cost in UX: https://www.nngroup.com/articles/interaction-cost-definition/
- Complexity in roguelike design: https://www.gamedeveloper.com/design/the-tyranny-of-complexity-in-game-design

**注意**：不评估策略深度本身，只评估执行负担。