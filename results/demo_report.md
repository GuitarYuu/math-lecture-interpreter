# 实时数学讲座解释器 — 第一阶段初步结果

- 素材：IWoAT 2022 Chromatic Lecture 8（BV1xT411w7kG）15:00–18:30 切片，210s
- ASR 后端：`cuda/float16`（加载 3.2s），分块 15s
- 术语库：3 个领域文件，热词 prompt 141 词

## 1. 延迟（实时可行性）

| 环节 | 每块平均耗时 | 相对块长（15s） |
|---|---|---|
| ASR | 0.86s | ×0.057 |
| GLM 纠错+翻译 | 12.85s | ×0.857 |

ASR+LLM 合计 ≈ 15s 语音约需 13.7s 处理（模拟串行；真实流式下 ASR 与 LLM 可流水线重叠）。

## 2. ASR 质量：无热词 vs 热词增强

| 指标 | baseline | 热词增强 |
|---|---|---|
| 评估术语命中总数 | 52 | **54** |
| 已知误听模式命中 | 3 处 ['homotopy actions', 'suspension actions', 'exactness actions'] | 4 处 |

<details><summary>逐术语命中</summary>

| 术语 | baseline | 热词 |
|---|---|---|
| axiom | 0 | 0 |
| homology | 6 | 6 |
| homotopy | 4 | 4 |
| suspension | 2 | 2 |
| additivity | 0 | 1 |
| exactness | 7 | 8 |
| graded | 1 | 1 |
| tensor | 5 | 5 |
| functor | 0 | 0 |
| CW | 3 | 3 |
| MU | 21 | 21 |
| cohomology | 0 | 0 |
| Whitehead | 0 | 0 |
| spectrum | 0 | 0 |
| category | 3 | 3 |
| natural transformation | 0 | 0 |

</details>

## 3. 纠错样例（确定性规则 + GLM）

**块 4（改动 21 词）**
- ASR 原文：`Then it will induce a sequence from MU star X, tensor R star, maps to MU star Y, tensor R star, and maps to MU star Z, tensor R star, and tensor products over MU star. The problem is that these`
- GLM 修正：`Then it will induce a sequence from MU^* X, tensor R^*, maps to MU^* Y, tensor R^*, and maps to MU^* Z, tensor R^*, and tensor products over MU^*. The problem is that these`
- 中文：那么它将诱导从MU^* X，张量R^*到MU^* Y，张量R^*，再到MU^* Z，张量R^*的序列，并且在MU^*上进行张量积。问题是这些

**块 1（改动 14 词）**
- ASR 原文：`So, for example, the homotopy actions, suspension actions, additivity actions, and the exactness actions. For the first three actions, these three actions will also hold in our assignment, like, for example, the homotopy action.`
- 确定性规则：[('homotopy actions', 'homotopy axioms'), ('suspension actions', 'suspension axioms'), ('additivity actions', 'additivity axioms'), ('exactness actions', 'exactness axioms')]
- GLM 修正：`So, for example, the homotopy axioms, suspension axioms, additivity axioms, and the exactness axioms. For the first three axioms, these three axioms will also hold in our assignment, like, for example, the homotopy axiom.`
- 中文：例如，同伦公理、悬置公理、加性公理以及正合性公理。对于前三个公理，这三个公理在我们的赋值中也成立，例如同伦公理。

**块 13（改动 11 词）**
- ASR 原文：`This is not just a mu star module. This is enjoys a rich structure. It is actually a co-module over mu star mu. So we recall.`
- GLM 修正：`This is not just a MU* module. This enjoys a rich structure. It is actually a comodule over MU* MU*. So we recall.`
- 中文：这不仅仅是一个MU*模。它拥有丰富的结构。实际上它是MU* MU*上的一个余模。所以我们回顾一下。

**块 2（改动 10 词）**
- ASR 原文：`For example, the homotopy actions hold this is because the mu star, the general homology mu star on x satisfy the homotopy actions, and these suspension actions and aty actions also satisfy. However,`
- 确定性规则：[('homotopy actions', 'homotopy axioms'), ('suspension actions', 'suspension axioms')]
- GLM 修正：`For example, the homotopy axioms hold this is because the mu star, the general homology mu star on x satisfy the homotopy axioms, and these suspension axioms and exactness axioms also satisfy. However,`
- 中文：例如，同伦公理成立，这是因为一般的同调 mu star 在 x 上满足同伦公理，并且这些悬置公理和正合性公理也满足。然而，

## 4. 分级解说（同一片段，两种听者）

- 滚动摘要：

### 数学系低年级本科生（学过数学分析/高代，未学拓扑与同调代数）

这段讲座在讨论如何构造一个真正的同调理论，以及当前方法的局限性。主讲人提到，如果我们有一个平坦模（flat module）MU*，那么我们构造的同调理论就是有效的，但这个条件过于严格，因为MU*是一个多项式环，其上的平坦模非常罕见。因此我们需要寻找更好的方式来描述平坦性，不只局限于MU*模。实际上，CW复形的同调不只是MU*模，它还具有丰富的结构，是一个MU*⊗MU*上的余模（comodule）。简单来说，当前方法条件太苛刻，我们需要更灵活的框架来描述同调理论。

### 非本方向研究生（熟悉范畴论与同调代数，不熟稳定同伦论）

这段讲座正在讨论如何构造广义同调理论及其平坦性条件的局限性。讲者指出，若一个R模是平坦的MU*模（MU是复 cobordism谱），则由此构造的同伦理论确实是同调理论，但这一条件过于严格，因为MU*是一个具有无限生成元的多项式环，其上的平坦模相当稀少。讲者进一步提出，应寻找更一般的平坦性描述方式，并指出CW复形X的广义同调不仅是一个MU*模，还具有更丰富的结构——它实际上是MU*⊗MU*上的余模。这暗示了我们需要从更一般的代数结构角度来理解同调理论，而不仅仅是局限于平坦模的条件。

## 5. 双语字幕样例（前 4 块）

> **[0s]** So, what is the general homology theory? So general homology theory is assignment of functors from a category of CW complexes to a category of graded abelian groups. For this assignment, you need to satisfy a series of
>
> 那么，什么是广义同调理论呢？广义同调理论是从 CW 复形范畴到分次交换群范畴的函子赋值。对于这个赋值，你需要满足一系列的

> **[15s]** So, for example, the homotopy axioms, suspension axioms, additivity axioms, and the exactness axioms. For the first three axioms, these three axioms will also hold in our assignment, like, for example, the homotopy axiom.
>
> 例如，同伦公理、悬置公理、加性公理以及正合性公理。对于前三个公理，这三个公理在我们的赋值中也成立，例如同伦公理。

> **[30s]** For example, the homotopy axioms hold this is because the mu star, the general homology mu star on x satisfy the homotopy axioms, and these suspension axioms and exactness axioms also satisfy. However,
>
> 例如，同伦公理成立，这是因为一般的同调 mu star 在 x 上满足同伦公理，并且这些悬置公理和正合性公理也满足。然而，

> **[45s]** the problem happens in the first condition, about the exactness. So what does μ be exactness? So the exactness means if you have a cofiber sequence, x maps to y maps to z in CW complexes.
>
> 问题出现在第一个条件，关于正合性。那么μ的正合性是什么意思呢？正合性意味着如果你有一个余纤维序列，在CW复形中，x映射到y映射到z。
