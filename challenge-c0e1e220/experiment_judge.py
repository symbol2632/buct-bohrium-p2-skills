# -*- coding: utf-8 -*-
"""
实验组间裁判（定稿版）：两样本 Welch t 检验 + 均值差置信区间 + Cohen's d + 置换检验交叉核对
                          + 功效/样本量附录（并入自毛坯 v2 power_planner）；≥3 组时降级为单因素方差分析 + 探索性两两比较
用法:
  python experiment_judge.py 两组数据.csv                       # 裁判 + 功效附录（附录可用 --no-plan 关闭）
  python experiment_judge.py 两组数据.csv --alpha 0.01 --power 0.9 --nlist 4,6,8,12
  python experiment_judge.py --plan --delta 2.5 --sd 1.3        # 只做功效规划（不需要数据）
纯标准库实现（t / F 分布 p 值用不完全 Beta 函数自算，不依赖 scipy）。示例数据为模拟数据。
"""
import argparse, csv, itertools, math, random, sys

TINY, EPS, MAXIT = 1e-30, 3e-7, 200


# ---------------- 分布工具 ----------------
def betainc(a, b, x):
    """正则化不完全 Beta 函数 I_x(a,b)（连分式，Numerical Recipes betacf）。"""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x)
    front = math.exp(lbeta) / a
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    if abs(d) < TINY:
        d = TINY
    d = 1.0 / d
    h = d
    for m in range(1, MAXIT + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < TINY:
            d = TINY
        c = 1.0 + aa / c
        if abs(c) < TINY:
            c = TINY
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < TINY:
            d = TINY
        c = 1.0 + aa / c
        if abs(c) < TINY:
            c = TINY
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < EPS:
            break
    return min(1.0, front * h)


def t_two_tail_p(t, df):
    """t 分布双侧尾概率。"""
    return betainc(df / 2.0, 0.5, df / (df + t * t))


def t_two_tail_quantile(q, df, lo=0.0, hi=1000.0):
    """反解：双侧尾概率为 q 的 t 临界值（二分法）。"""
    for _ in range(80):
        mid = (lo + hi) / 2
        if t_two_tail_p(mid, df) > q:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def f_upper_p(f, df1, df2):
    """F 分布右尾概率 P(F > f)。"""
    return betainc(df2 / 2.0, df1 / 2.0, df2 / (df2 + df1 * f))


def t_pdf(t, df):
    c = math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2)) / math.sqrt(df * math.pi)
    return c * (1 + t * t / df) ** (-(df + 1) / 2)


def p_simpson(t0, df, n=20000):
    """数值积分法双侧 p（Simpson 公式，与连分式互相独立的计算通道）。"""
    hi = 60.0
    h = (hi - t0) / n
    s = t_pdf(t0, df) + t_pdf(hi, df)
    for i in range(1, n):
        s += (4 if i % 2 else 2) * t_pdf(t0 + i * h, df)
    return 2 * s * h / 3


# ---------------- 数据与统计量 ----------------
def load(path):
    groups = {}
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            g = (row.get("group") or "").strip()
            v = (row.get("value") or "").strip()
            if not g or not v:
                continue
            try:
                x = float(v)
            except ValueError:
                sys.exit(f"错误：组 {g} 的数值 {v!r} 无法解析为数字")
            groups.setdefault(g, []).append(x)
    return groups


def stats(xs):
    n = len(xs)
    m = sum(xs) / n
    s = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    return n, m, s


def skew_z(xs):
    """偏度 z 分数：|z|>2 提示分布显著偏斜（正态性不足的粗筛，不能替代正态性检验）。"""
    n, m, s = stats(xs)
    if n < 8 or s == 0:
        return None
    g1 = sum(((x - m) / s) ** 3 for x in xs) * n / ((n - 1) * (n - 2))
    ses = math.sqrt(6 * n * (n - 1) / ((n - 2) * (n + 1) * (n + 3)))
    return g1 / ses


def perm_p(xs1, xs2, obs_diff, n_perm=10000, seed=42):
    rnd = random.Random(seed)
    pool = xs1 + xs2
    n1 = len(xs1)
    cnt = 0
    for _ in range(n_perm):
        rnd.shuffle(pool)
        d = sum(pool[:n1]) / n1 - sum(pool[n1:]) / (len(pool) - n1)
        if abs(d) >= abs(obs_diff):
            cnt += 1
    return (cnt + 1) / (n_perm + 1)


def welch(x1, x2):
    n1, m1, s1 = stats(x1)
    n2, m2, s2 = stats(x2)
    v1, v2 = s1 * s1 / n1, s2 * s2 / n2
    se = math.sqrt(v1 + v2)
    diff = m1 - m2
    t = diff / se
    df = (v1 + v2) ** 2 / (v1 * v1 / (n1 - 1) + v2 * v2 / (n2 - 1))
    sp = math.sqrt(((n1 - 1) * s1 ** 2 + (n2 - 1) * s2 ** 2) / (n1 + n2 - 2))
    return dict(n1=n1, m1=m1, s1=s1, n2=n2, m2=m2, s2=s2, v1=v1, v2=v2, se=se, diff=diff, t=t, df=df,
                p=t_two_tail_p(abs(t), df), sp=sp, d=diff / sp)


# ---------------- 功效 / 样本量（并入自 v2） ----------------
def phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def power_at(n, delta, sd, alpha):
    """每组 n 个样本时双侧 t 检验的功效（非中心 t 的正态近似）。"""
    z_a = t_two_tail_quantile(alpha, df=1e9)          # df→∞ 即正态 z 分位数
    ncp = abs(delta) / (sd * math.sqrt(2.0 / n))
    return phi(ncp - z_a)


def required_n(delta, sd, alpha, target):
    """正态近似初值 + t 分位数迭代修正；返回 (最小达标 n, 迭代记录)。"""
    z_a = t_two_tail_quantile(alpha, df=1e9)
    z_b = t_two_tail_quantile(1 - target, df=1e9)
    n0 = math.ceil(2 * (z_a + z_b) ** 2 * sd ** 2 / delta ** 2)
    log = [f"初值（正态近似）: n = 2×({z_a:.3f}+{z_b:.3f})²×{sd:.3f}²/{delta:.3f}² = {n0}"]
    n = max(n0, 2)
    for i in range(1, 51):
        p = power_at(n, delta, sd, alpha)
        log.append(f"迭代 {i}: n={n} → 功效={p:.4f}" + ("（达标）" if p >= target else ""))
        if p >= target:
            break
        n += 1
    while n > 2 and power_at(n - 1, delta, sd, alpha) >= target:
        n -= 1
        log.append(f"向下收缩: n={n} → 功效={power_at(n, delta, sd, alpha):.4f}（仍达标）")
    return n, log


def print_plan(delta, sd, alpha, target, nlist, source):
    print(f"\n== 功效/样本量附录（α={alpha}，目标功效={target}；δ 与 σ 来源：{source}）==")
    n, log = required_n(delta, sd, alpha, target)
    for line in log:
        print("  " + line)
    if n > 500:
        print(f"每组需要 {n} 个样本（>500），该效应量在常规实验量级下不现实，建议增大目标差异或降低功效要求后重估。")
        return
    print(f"{'每组n':>6} | {'功效':>8}")
    for nv in nlist:
        p = power_at(nv, delta, sd, alpha)
        print(f"{nv:>6} | {p:>8.4f}" + (" ←达标线" if nv == n else ""))
    print(f"✔ 要以 ≥{target:.0%} 的把握检出 {delta:.3f} 的差异（双侧 α={alpha}），每组至少测 {n} 个样本（共 {2 * n} 个）。")
    print("前提：两组方差相近、数据近似正态、样本独立；功效用非中心 t 的正态近似计算，n 很小时略偏乐观。")


# ---------------- 主流程 ----------------
def judge_pair(g1, g2, x1, x2, alpha, args, label=""):
    w = welch(x1, x2)
    n1, n2, df, se, diff = w["n1"], w["n2"], w["df"], w["se"], w["diff"]
    tcrit = t_two_tail_quantile(alpha, df)
    lo, hi = diff - tcrit * se, diff + tcrit * se
    print(f"\n== 验算区（Welch t，中间量可核对）{label} ==")
    print(f"s1²/n1 = {w['s1']:.4f}²/{n1} = {w['v1']:.6f}")
    print(f"s2²/n2 = {w['s2']:.4f}²/{n2} = {w['v2']:.6f}")
    print(f"SE = sqrt({w['v1']:.6f}+{w['v2']:.6f}) = {se:.6f}")
    print(f"均值差 {g1}−{g2} = ({w['m1']:.4f}−{w['m2']:.4f}) = {diff:+.4f}")
    print(f"t = {diff:+.4f}/{se:.6f} = {w['t']:.4f}")
    print(f"df(Welch–Satterthwaite) = ({w['v1']:.6f}+{w['v2']:.6f})²/({w['v1']:.6f}²/{n1 - 1}+{w['v2']:.6f}²/{n2 - 1}) = {df:.3f}")
    print(f"双侧 p（不完全 Beta 函数自算，未用 scipy）= {w['p']:.5f}（检验水平 α={alpha}）")
    print(f"均值差 {100 * (1 - alpha):.0f}% 置信区间 = {diff:+.4f} ± {tcrit:.4f}×{se:.6f} = [{lo:+.4f}, {hi:+.4f}]")

    p_num = p_simpson(abs(w["t"]), df)
    rel = abs(p_num - w["p"]) / max(w["p"], 1e-12) * 100
    print("\n== 交叉核对 1：数值积分法（Simpson，确定性通道）==")
    print(f"数值积分 p = {p_num:.5f}；与解析 p 相对偏差 = {rel:.2f}%"
          + ("（自洽 ✓）" if rel < 1 else "（⚠️不自洽，勿引用解析 p）"))
    consistent = rel < 1

    if not args.skip_perm:
        pp = perm_p(x1, x2, diff, args.nperm, args.seed)
        print(f"\n== 交叉核对 2：置换检验（seed={args.seed}, {args.nperm} 次重排，非参数参考）==")
        print(f"置换 p = {pp:.5f}。小样本时置换分布与 t 近似本就有差异，且小 p 受蒙特卡洛噪声影响大，仅作参考不做硬判定。")

    d = w["d"]
    level = "小" if abs(d) < 0.5 else ("中" if abs(d) < 0.8 else "大")
    print("\n== 效应量 ==")
    print(f"合并标准差 s_p = {w['sp']:.4f}；Cohen's d = (均值差 {g1}−{g2})/s_p = {d:+.3f}（{level}效应；"
          f"符号约定：d>0 表示 {g1} 均值更高，d<0 表示 {g2} 更高）")

    z1, z2 = skew_z(x1), skew_z(x2)
    print("\n== 正态性粗筛（偏度提示）==")
    for g, z in ((g1, z1), (g2, z2)):
        if z is None:
            print(f"{g}: 样本量 <8，偏度无法可靠估计，不作判断")
        elif abs(z) > 2:
            print(f"⚠️ {g}: 偏度 z={z:+.2f}（|z|>2），分布明显偏斜，t 检验结论请以置换检验为主要参考")
        else:
            print(f"{g}: 偏度 z={z:+.2f}（|z|≤2），未见明显偏斜（粗筛，不等于通过正态性检验）")

    sig = w["p"] < alpha
    higher, lower = (g1, g2) if diff > 0 else (g2, g1)
    print(f"\n== 人话结论 ==")
    if sig:
        print(f"✔ p={w['p']:.4f} < {alpha}：{higher} 的均值高于 {lower}，差 {abs(diff):.4f}"
              f"（均值差 {g1}−{g2} 的 {100 * (1 - alpha):.0f}% 置信区间 [{lo:+.4f}, {hi:+.4f}]，不含 0），"
              f"效应量{level}（d={abs(d):.2f}）。")
    else:
        print(f"✘ p={w['p']:.4f} ≥ {alpha}：尚不能认为两组有差异；p 不显著不代表“无差异”，"
              f"可能是功效不够（置信区间 [{lo:+.4f}, {hi:+.4f}] 显示差异可能的范围）。")
    if min(n1, n2) < 10:
        print(f"⚠️注意：最小组样本量仅 {min(n1, n2)}（<10），结论稳健性有限，建议参考下方功效附录。")
    if not consistent:
        print("⚠️解析 p 与数值积分不自洽，本页结论暂不可引用。")
    return w


def anova(groups, alpha):
    print("\n== 单因素方差分析（基础版：F 检验，各组视为独立、等方差假定）==")
    allv = [x for xs in groups.values() for x in xs]
    k = len(groups)
    N = len(allv)
    gm = sum(allv) / N
    ssb = sum(len(xs) * (sum(xs) / len(xs) - gm) ** 2 for xs in groups.values())
    ssw = sum((x - sum(xs) / len(xs)) ** 2 for xs in groups.values() for x in xs)
    df1, df2 = k - 1, N - k
    F = (ssb / df1) / (ssw / df2)
    p = f_upper_p(F, df1, df2)
    print(f"组间平方和 = {ssb:.4f}，组内平方和 = {ssw:.4f}；df1={df1}，df2={df2}")
    print(f"F = ({ssb:.4f}/{df1})/({ssw:.4f}/{df2}) = {F:.4f}，右尾 p = {p:.5f}")
    print("✔ 至少有一组均值与其他组不同" if p < alpha else "✘ 未发现组间均值差异（不显著≠相同）")
    print("注：未做事后检验校正；下面按 Bonferroni 校正后的 α 做探索性两两 Welch 比较，仅供定位差异来源。")
    m = k * (k - 1) / 2
    a_adj = alpha / m
    print(f"两两比较 {int(m)} 对，Bonferroni 校正后每对 α = {alpha}/{int(m)} = {a_adj:.5f}")
    for g1, g2 in itertools.combinations(groups, 2):
        w = welch(groups[g1], groups[g2])
        mark = "✔" if w["p"] < a_adj else "✘"
        print(f"  {mark} {g1} vs {g2}: 均值差 {w['diff']:+.4f}，p={w['p']:.5f}，d={w['d']:+.3f}")


def main():
    ap = argparse.ArgumentParser(description="实验组间裁判")
    ap.add_argument("csv", nargs="?", help="数据 CSV（group,value 两列）")
    ap.add_argument("--alpha", type=float, default=0.05, help="显著性水平（默认 0.05）")
    ap.add_argument("--power", type=float, default=0.8, help="功效附录的目标功效（默认 0.8）")
    ap.add_argument("--nlist", default="4,5,6,8,10,12,16,20", help="n–功效对照表的 n 列表")
    ap.add_argument("--nperm", type=int, default=10000, help="置换检验重排次数（默认 10000）")
    ap.add_argument("--seed", type=int, default=42, help="置换检验随机种子（默认 42）")
    ap.add_argument("--skip-perm", action="store_true", help="跳过置换检验")
    ap.add_argument("--no-plan", action="store_true", help="不输出功效/样本量附录")
    ap.add_argument("--plan", action="store_true", help="只做功效规划（需 --delta 与 --sd）")
    ap.add_argument("--delta", type=float, help="目标检出差异（功效规划用）")
    ap.add_argument("--sd", type=float, help="标准差（功效规划用）")
    args = ap.parse_args()
    if not 0 < args.alpha < 1 or not 0.5 <= args.power < 1:
        sys.exit("错误：--alpha 须在 (0,1)，--power 须在 [0.5,1)")
    try:
        nlist = sorted({int(x) for x in args.nlist.split(",") if x.strip()})
    except ValueError:
        sys.exit("错误：--nlist 应为逗号分隔的整数，如 4,5,6,8")
    if not nlist:
        sys.exit("错误：--nlist 不能为空")

    if args.plan:
        if args.csv:   # 毛坯 v2 用法：从预实验两组数据估计 δ 与 σ
            try:
                f = open(args.csv, encoding="utf-8-sig")
            except FileNotFoundError:
                sys.exit(f"错误：找不到数据文件 {args.csv}")
            with f:
                groups = load(args.csv)
            if len(groups) != 2:
                sys.exit(f"错误：--plan 从数据估计时需要恰好 2 组，实际 {len(groups)} 组")
            x1, x2 = list(groups.values())
            if len(x1) < 2 or len(x2) < 2:
                sys.exit("错误：每组至少 2 个样本才能估计标准差")
            w = welch(x1, x2)
            if w["diff"] == 0 or w["sp"] == 0:
                sys.exit("错误：均值差或合并标准差为 0，无法做功效规划")
            delta, sd, source = abs(w["diff"]), w["sp"], f"预实验 {args.csv} 的两组估计"
            g1, g2 = list(groups)
            print("== 预实验估计 ==")
            print(f"{g1}: n={w['n1']} 均值={w['m1']:.3f} 标准差={w['s1']:.3f}")
            print(f"{g2}: n={w['n2']} 均值={w['m2']:.3f} 标准差={w['s2']:.3f}")
            print(f"δ=|均值差|={delta:.3f}；σ=合并标准差={sd:.3f}（预实验估计，正式实验按此设计）")
        else:
            if args.delta is None or args.sd is None:
                ap.error("--plan 需要提供预实验 CSV，或同时提供 --delta 与 --sd")
            delta, sd, source = args.delta, args.sd, "手填参数"
            print("== 手动参数 ==")
            print(f"δ={delta:.3f}，σ={sd:.3f}")
        if delta <= 0:
            sys.exit("错误：δ=0 意味着要检出“零差异”，需求本身有问题")
        if sd <= 0:
            sys.exit("错误：σ 必须 >0")
        print_plan(delta, sd, args.alpha, args.power, nlist, source)
        return

    if not args.csv:
        ap.error("需要数据 CSV，或用 --plan --delta … --sd … 做功效规划")
    try:
        f = open(args.csv, encoding="utf-8-sig")
    except FileNotFoundError:
        sys.exit(f"错误：找不到数据文件 {args.csv}")
    with f:
        groups = load(args.csv)
    if len(groups) < 2:
        sys.exit(f"错误：至少需要 2 组，实际 {len(groups)} 组: {list(groups)}")
    for g, xs in groups.items():
        if len(xs) < 2:
            sys.exit(f"错误：组 {g} 只有 {len(xs)} 个样本，至少需要 2 个才能估计方差")
        if stats(xs)[2] == 0:
            sys.exit(f"错误：组 {g} 方差为 0（数据退化），拒绝给结论")

    print("== 分组统计 ==")
    for g, xs in groups.items():
        n, m, s = stats(xs)
        print(f"{g}: n={n} 均值={m:.4f} 样本标准差={s:.4f}")

    if len(groups) > 2:
        print(f"\n⚠️检测到 {len(groups)} 组：两两 t 检验会抬高二类错误（多重比较），这里降级为单因素方差分析，"
              f"不输出单一“人话结论”；如需正式比较请预先指定要检验的两组。")
        anova(groups, args.alpha)
        return

    g1, g2 = list(groups)
    w = judge_pair(g1, g2, groups[g1], groups[g2], args.alpha, args)
    if not args.no_plan:
        print_plan(abs(w["diff"]), w["sp"], args.alpha, args.power, nlist,
                   f"本次两组观测的均值差 {abs(w['diff']):.3f} 与合并标准差 {w['sp']:.3f}（基于已观测效应，偏乐观，仅供补样参考）")


if __name__ == "__main__":
    main()
