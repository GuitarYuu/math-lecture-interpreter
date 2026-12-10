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
}

RULES = []
