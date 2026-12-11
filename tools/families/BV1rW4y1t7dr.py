# -*- coding: utf-8 -*-
# Chromatic L10「Nilpotence Theorem & Proof of Thick Subcategory Theorem」(BV1rW4y1t7dr) 的人工修订规则。
# 2026-12-05：重切 L10 分段演示（整讲第 28–32 块）逐句核对时补的。
# 2026-12-10：通读第 180–190 句（用幂零性定理把「K(n) 检测」归结为「MU 检测」的那一步）发现
#             审校把 nilpotent 一律"修"成了读得通的错词 phantom，Quillen 定理也是同一个毛病。

SPECIAL = {
    171: [(r"near potent", "nilpotent",
           "误听：整段在证幂零性定理，上一句刚说 Hurewicz 不变量消失，这里是「x 在这个意义下幂零」")],
    # 这一段的论证：x 的 K(n)-同调 Hurewicz 像为零 ⇒ x 幂零。归结：只需证 T 是 MU-零调的——
    # 「由幂零性定理（MU 检测幂零类），要证 x 幂零只需证它在 MU-同调里的像为零」。旁证：
    # "we already know that MU detects the nilpotent classes" 正是幂零性定理的表述之一（第 107–108 句）。
    183: [(r"by Lemma 1 and the Quillen theorem\. So, by Quillen theorem, Quillen",
           "by Lemma 1 and the nilpotence theorem. So, by nilpotence theorem, nilpotence",
           "Quillen=nilpotence 误听（审校从人名表里挑了个名字）：这一条定理的内容是「MU 检测幂零类」")],
    184: [(r"MU detects the phantom classes", "MU detects the nilpotent classes", "phantom=nilpotent")],
    185: [(r"K\(n\) also detects phantom classes", "K(n) also detects nilpotent classes", "phantom=nilpotent")],
    186: [(r"by the phantom theorem", "by the nilpotence theorem", "幻影定理=幂零性定理")],
    187: [(r"x is phantom", "x is nilpotent", "phantom=nilpotent")],
    188: [(r"x is phantom", "x is nilpotent", "phantom=nilpotent")],
    # 第 191 句：Landweber 定理构造的是高度 n 的谱（pn 应是讲者对 n 型谱的记号，没动，待听原音）。
    #             下一块是等了两分钟再接着讲（speakers cut off = 连接断了）。
    191: [(r"called high end called pn", "called height n, called pn", "high end=height n（色层的高度）")],
    # 2026-12-10 过目解说时又看到的（记号被识别成了词）
    194: [(r"that MU star key is trivial", "that MU_*(T) is trivial", "star key = _*(T)：望远镜 T 的 MU-同调平凡（上一行 mu acyclic 的另一种说法）")],
    198: [(r"this is b0, b1, until bn-1\.", "this is v0, v1, until v_{n-1}.",
           "构造 n 型谱 P_n 用的是 v₀, v₁, …, v_{n−1}（下面 P₀ 就是 BP）；b = v 的误听")],
    265: [(r"K\(m\) star key", "K(m)_*(T)", "star key = _*(T)")],
    277: [(r"the Allen-Bert-McLean spectra", "the Eilenberg-MacLane spectra",
           "域谱只有 Morava K-理论与 Eilenberg–MacLane 谱 HF；同规则库里的 allen-brown-mclean / Eilenburg McClain")],
    # 2026-12-11 验证并入规则库的规则时发现的残留：原始识别 spanning Whitehead = Spanier–Whitehead
    386: [(r"the spanning Whitehead itself is kind of a ring spectrum",
           "the Spanier-Whitehead dual itself is kind of a ring spectrum",
           "Spanier–Whitehead 对偶（它是个谱，所以能说「有点像环谱」）")],
    # 2026-12-11 过目解说时看到的：讲者口头念的记号（star t = ∧T，star T = _*(T)）原样留在了字幕里，
    # 第 45 块的解说把 Pm plus one star t 读成了 P_{m+1} × S^1。按上下文写成记号。
    7: [(r"pi star of K\(n\) is isomorphic to Fp and Vn plus minus one\.",
         "π_*(K(n)) is isomorphic to F_p[v_n^{±1}].",
         "Morava K-理论的系数环是 𝔽_p[v_n^{±1}]（上一句：它的同伦群是分次域）")],
    223: [(r"Pn star t is trivial", "P_n ∧ T is trivial", "star t = ∧T")],
    224: [(r"The P0 star t is trivial", "The P_0 ∧ T is trivial", "star t = ∧T")],
    226: [(r"to prove that Pn-1 is trivial, Pn-2 is trivial",
           "to prove that P_{n-1} ∧ T is trivial, P_{n-2} ∧ T is trivial",
           "讲者把 P_{n-1} ∧ T 简说成 P_{n-1}（上一句、下一句都带 star t）")],
    227: [(r"until the p0 star t is trivial", "until the P_0 ∧ T is trivial", "star t = ∧T；P 大写，同第 224 句")],
    229: [(r"between Pm and Pm plus one", "between P_m and P_{m+1}", "念出来的下标")],
    230: [(r"that Pm plus one star t is trivial", "that P_{m+1} ∧ T is trivial", "star t = ∧T")],
    240: [(r"since this BP star$", "since this BP_*(T)", "star T = _*(T)（同第 194、265 句）；T 原在下一行行首")],
    241: [(r"^T is isomorphic to BP star T with BP inverted\.", "is isomorphic to BP_*(T) with BP inverted.",
           "star T = _*(T)；行首的 T 并到上一行")],
    242: [(r"this one BP BP inverted and then star T\.", "this one BP, with BP inverted, and then _*(T).",
           "star T = _*(T)")],
    247: [(r"BP inverse star T is trivial", "BP inverse_*(T) is trivial", "star T = _*(T)；BP inverse 是讲者对「BP 取逆」的叫法")],
    261: [(r"E1 star t, E0 star t, E1 star t", "E_1 ∧ T, E_0 ∧ T, E_1 ∧ T", "star t = ∧T")],
    281: [(r"of K\(m\) star x tensor with itself over K\(m\) star and",
           "of K(m)_*(x) tensor with itself over K(m)_* and",
           "K(m) 同调 = 系数环 K(m)_* 上的张量积（下一句：because this is a field）")],
    342: [(r"like the V star here", "like the V^* here", "线性代数类比里的对偶空间 V^*（第 331 句 v tensor v star）")],
    374: [(r"the g star\.", "the g_*.", "g 诱导的在同调/同伦群上的映射 g_*")],
    413: [(r"if X M plus one is trivial", "if x^{m+1} is trivial", "1 − x 求逆的类比：x 的 m+1 次幂为零")],
    237: [(r"the VM multiplication is invertible", "the v_m multiplication is invertible", "VM = v_m（与上一块的 P_m 配套的自映射）")],
    238: [(r"We know that PM is a module", "We know that P_m is a module", "PM = P_m")],
    239: [(r"sorry, PM is a module over MU, actually MU\*", "sorry, P_m is a module over MU, actually MU_*", "PM = P_m；MU* = MU_*（系数环）")],
}

CN = {
    171: "它是说，如果 x 在这个意义上是幂零的，那么只需说明 T",
    183: "是平凡的。因此，根据引理 1 和幂零性定理。因此，根据幂零性定理，幂零性",
    184: "定理在这里，我们已经知道 MU 能检测幂零类。",
    185: "所以这里我们正在证明 K(n) 也能检测幂零类。所以我们已经假设",
    186: "x 在 K(n) 同调中的 Hurewicz 像是平凡的。因此根据幂零性定理，要证明",
    187: "x 是幂零的，只需证明 x 在 mu 中的像是平凡的。",
    188: "根据引理一，要证明 x 是幂零的，只需证明",
    191: "一些一些谱，称为高度 n 的谱，叫做 pn，哎呀，看来我们的扬声器断开了",
    194: "也就是 MU_*(T) 是平凡的。",
    198: "也就是 v₀、v₁，直到 v_{n−1}。接下来有些细节我要跳过，比如",
    265: "K(m)_*(T)",
    277: "我认为只有 K(m) 谱和定义域的 Eilenberg–MacLane 谱满足这个条件，因为",
    386: "Spanier–Whitehead 对偶本身有点像环谱，所以你可以让它",
    7: "我们知道 π_*(K(n)) 同构于 F_p[v_n^{±1}]。",
    223: "平凡的。对某个 n 应当是平凡的。所以存在 n 使得 P_n ∧ T 是平凡的。",
    224: "我们最终的目标，就是证明它是平凡的：P_0 ∧ T 是平凡的。",
    226: "对吧？递减地。我们用它来证明 P_{n−1} ∧ T 是平凡的、P_{n−2} ∧ T 是平凡的，等等",
    227: "直到 P_0 ∧ T 是平凡的，这就是这个证明的策略。所以我们用归纳法",
    229: "在 P_m 与 P_{m+1} 之间的映射，记住这一点；我们要用归纳法，所以假设",
    230: "P_{m+1} ∧ T 是平凡的；从这个假设出发，那么我们的目标",
    240: "这一个。这是 MU 上的模，并且把 BP 的元素取了逆。所以，我是说，由于这个 BP_*(T)",
    241: "同构于取逆之后的 BP_*(T)。",
    242: "所以你可以考虑这一个：BP，把 BP 取逆，然后取 _*(T)。",
    247: "BP-inverse_*(T) 是平凡的。",
    261: "E_1 ∧ T、E_0 ∧ T、E_1 ∧ T，它们一个接一个都是平凡的。如果我们已经知道这一点，",
    281: "K(m)_*(x) 在 K(m)_* 上与自身的张量积，这是因为它是域",
    342: "而 DX 在这里扮演 V^* 的角色。",
    374: "然后我们考虑 g_*。",
    413: "比如说，如果 x 的 m+1 次幂是平凡的，是幂零的，",
    237: "这里的 v_m 乘法是可逆的，因此它是同构的。由于它是可逆的，",
    238: "这两个是相同的。然后这里是神奇的一步。我们知道 P_m 是一个模，",
    239: "抱歉，P_m 是 MU 上的模，更准确地说 MU_* 上的模，那么在这里我们要用、考虑这",
}

RULES = []
