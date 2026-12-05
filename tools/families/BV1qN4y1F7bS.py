# -*- coding: utf-8 -*-
"""Chromatic L9「Thick Subcategories & the Balmer Spectrum」（BV1qN4y1F7bS）的人工修订规则。

这一讲识别质量好：一轮 44 处、二轮 9 处，各有一处改错的人名——
  第 226 句 Farmer and Sanders → 一轮改成 Ravenel and Sanders，应为 Balmer and Sanders
    （同一定理在第 231、241 句都写作 Balmer and Sanders：几何不动点诱导的映射联合满、两原理想同像当且仅当子群共轭）
  第 189 句 Louis and Steinberg → 二轮改成 J.P. May and Steinberg，应为 Lewis and Steinberger
    （下一句给出书名 Equivariant Stable Homotopy Theory：Lewis–May–Steinberger 合著）
其余是通读全文挑出来的可确定的小残留。
"""

SPECIAL = {
    53: [(r"the homology advantages for all$", "the homology vanishes for almost",
          "与第 55 句同一说法：the homology vanishes for almost all values of k（almost 被切到下一行行首）")],
    54: [(r"^most all values of k", "all values of k", "同上一句")],
    198: [(r"for genuine Z-spectrum", "for genuine G-spectra", "G-spectra")],
    199: [(r"^R-Z graded", "RO(G)-graded", "RO(G)-分次（上一行行尾是 an）")],
}

RULES = [
    (r"\bsixth category\b", "thick category", "sixth = thick（一轮修了 six，漏了 sixth）"),
    (r"build up extensor Y", "build up x tensor Y", "x tensor Y（第 98 句：x tensor y is also in T）"),
    (r"build up X tends to Y", "build up X tensor Y", "tensor"),
    (r"joined with v_n to positive negative one", "smashed with v_n to the power negative one", "smash / to the power"),
    (r"that Hannah just", "that Hana just", "Hana（L3 里同一称呼：Thank you for the introduction, Hana）"),
    (r"the proper thick tensor ideals", "the prime thick tensor ideals", "prime（第 163 句：prime thick tensor ideals）"),
    (r"and Ravenel and Sanders show", "and Balmer and Sanders show", "Balmer and Sanders；一轮把原识别 Farmer 改成了 Ravenel"),
    (r"the farmers in Sanders", "Balmer and Sanders", "Balmer and Sanders"),
    (r"jointly subjective", "jointly surjective", "surjective（第 236 句已写作 jointly surjective）"),
    (r"then they are subjective", "then they are surjective", "surjective"),
    (r"^J\.P\. May and Steinberg", "Lewis and Steinberger",
     "Lewis–May–Steinberger《Equivariant Stable Homotopy Theory》；二轮把原识别 Louis 改成了 J.P. May"),
    (r"\bfixed point factors\b", "fixed point functors", "functor"),
    (r"\bfixed point factor\b", "fixed point functor", "functor"),
    (r"all t, all prime t", "all p, all prime p", "素数 p"),
    (r"\bthe two rank\b", "the 2-rank", "2-rank"),
    (r"\bthe P rank\b", "the p-rank", "p-rank"),
    (r"the P torsion", "the p-torsion", "p-torsion"),
    (r"\bVN self-maps\b", "v_n self-maps", "v_n self-maps"),
    (r"chromatic chromatic theory", "chromatic theory", "口误重复"),
    (r"Epivariant Homotopy Theory", "Equivariant Homotopy Theory", "Equivariant"),
    (r"thank Winan", "thank Weinan", "Weinan（第 0 句：Wei-nan Lin）"),
    (r"make some complimentary\.", "make some comments.", "comments"),
    (r"the spectrum kn\b", "the spectrum K(n)", "K(n)"),
    (r"type in spectrum", "type n spectrum", "type n"),
    (r"K-N homology", "K(n) homology", "K(n)"),
    (r"k-n homology", "K(n) homology", "K(n)"),
    (r"coefficient fp\b", "coefficient F_p", "F_p"),
    (r"\bin t\b", "in T", "thick subcategory T"),
    (r"thick subcategories in Balmer spectrum", "thick subcategories and the Balmer spectrum", "讲座题目"),
    (r"for M less than N", "for m less than n", "与第 41 句一致（小写）"),
    (r"\bP-local\b", "p-local", "p-local"),
    (r"\blurie's", "Lurie's", "Lurie"),
]
