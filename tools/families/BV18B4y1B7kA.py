# -*- coding: utf-8 -*-
# Chromatic L3「Spectra and Smash Products」(BV18B4y1B7kA) 的人工修订规则。
# 2026-12-10：给速查词库补词条时通读这一讲（第 120–320 句）发现的残留误听，都有讲座内部的旁证。

SPECIAL = {
    158: [(r"The Morse theorem", "The McClure theorem",
           "Morse=McClure 误听：McClure 定理说严格交换环谱的 Ω∞ 是 Eilenberg–MacLane 空间的乘积，"
           "下一句正是在用它推出矛盾（Lewis 的论证）")],
    166: [(r"a stabilization factor", "a stabilization functor", "factor=functor 误听；同第 243 句")],
    171: [(r"Elmendorf, Krause, Mandel, May", "Elmendorf, Kriz, Mandell, May",
           "EKMM 四人 = Elmendorf–Kriz–Mandell–May，讲者这一句末尾自己说了缩写 EKMM")],
    172: [(r"Mandel, May, Schwede, Shipley", "Mandell, May, Schwede, Shipley", "同上，Mandell")],
    216: [(r"UKK approach", "EKMM approach", "UKK=EKMM（S-模那一套，第 171 句）")],
    243: [(r"the stabilization factor", "the stabilization functor", "factor=functor 误听；同第 166 句")],
    249: [(r"the objects are vibrant", "the objects are fibrant",
           "vibrant=fibrant（纤维性的）误听；第 271 句同一个说法识别对了，译文当时也是猜对的")],
    275: [(r"So with equivalence,", "So weak equivalence,",
           "with=weak 误听：上一句是 You invert the …（把弱等价翻转），这里在说弱等价")],
    # 核对人名时又找到两处带旁证的（12-10 下午）
    13: [(r"it's Carrie's note\. Carrie Milkwich's note", "it's Cary's note. Cary Malkiewich's note",
          "讲义 = Cary Malkiewich 的《The stable homotopy category》（Binghamton 的在线讲义）："
          "讲者这一句自己报了标题 the stable homotopy category，姓氏读音也吻合")],
    173: [(r"from Carriés notes", "from Cary's notes", "同第 13 句")],
    174: [(r"Schwede, Shipley, and Smith", "Hovey, Shipley, and Smith",
           "原始识别是 Povey（= Hovey），第一遍纠错把它改成了 Schwede；"
           "对称谱的论文是 Hovey–Shipley–Smith（Symmetric spectra, 2000）")],
    236: [(r"Carrie said the same thing", "Cary said the same thing", "同第 13 句")],
    # 2026-12-11 过目解说时看到的：论文标题。按发表时的题目改（外部知识，可对照幻灯片核实）
    148: [(r"Is There a Convenient Notion of Spectra\?", "Is There a Convenient Category of Spectra?",
           "Lewis 这篇论文的题目是 Is there a convenient category of spectra?（上一句说的也是"
           " no notion of category of spectra satisfy the axiom，notion/category 被听串了）")],
}

CN = {
    158: "McClure 定理说，嗯，具有严格环结构的东西没有那么多",
    166: "好的，让我试着检查有没有问题。是的，Q 是一个稳定化函子，定义为这个的余极限",
    171: "我要补充的是，S-模，这是由 Elmendorf、Kriz、Mandell 和 May 提出的，简称为 EKMM。",
    172: "然后，Mandell、May、Schwede 和 Shipley 提出了正交谱的概念。",
    216: "EKMM 方法是非常非平凡的，而且我肯定遗漏了很多细节，有时",
    243: "公理，即稳定化函子与单位不同，单位就像无穷环路、",
    249: "然后所有对象都是纤维性的。",
    275: "所以关于弱等价，我没有更好的说法",
    # 以下只改译文：loop infinity / suspension infinity（Ω∞、Σ∞）被机器译成「环路无穷大、悬置无穷大」「环路无穷积」等
    128: "谱之间的伴随关系，即 Ω∞（无穷环路）与 Σ∞（无穷悬置）。并且我们也想要它们保持",
    152: "是我们范畴中的一个交换幺半群。因为我们的 Ω∞（无穷环路）作为伴随关系的一部分",
    153: "是一个松弛（lax）对称幺半函子，所以我们把它用在球谱上",
    155: "这就是对 S⁰（0 维球面）做的 Σ∞、Ω∞。根据公理 5，我们",
    162: "语句，抱歉，那么这个谱的 Ω∞（无穷环路）是 Eilenberg–MacLane 空间的乘积",
    186: "也就是 ℝ^∞，然后我们让这个谱具有一个分次结构。在他们的论文中也称之为",
    247: "嗯，Ω∞（无穷环路）会严格地给你",
    248: "第零个空间的信息。",
    318: "之类的。所以它不是 E∞ 环谱。好的，所以我想这就是我第一场演讲的",
    13: "哦，是 Cary 的笔记。Cary Malkiewich 的笔记，《稳定同伦范畴》",
    173: "还有这张图，我是从 Cary 的笔记里拿的，功劳归他。",
    174: "后来，Hovey、Shipley 和 Smith 提出了对称谱的概念。",
    # 第 234–239 句：译文整体后移了半句，237–239 句行首还带着编号「1. 2. 3.」
    234: "但至少我们有了一个公式，这已经是很大的进展。而且这个公式要",
    235: "容易得多——从 EKMM 的做法来看。好的，对于正交谱我就走个捷径，",
    236: "因为它几乎是一样的，Cary 也讲过同样的内容，抱歉。好，所以如果你把",
    237: "Σₙ-等变的换成 O-等变的（O 是正交群），那么一切",
    238: "都照搬过来，就得到正交谱。不过，理解正交谱最现代的方式，是去构造一个正交范畴，",
    239: "把正交谱看成从这个范畴出发的一个函子，",
    148: "《有没有一种方便的谱的范畴？》这是一篇写得非常好的论文。",
}

RULES = []
