"""计数对账：门面文档里的数字 vs 机器此刻的实数——数字不再经过人手。

由来（三次复发同一病）：README 曾自称"跨包 import 仅 6 条"（实际 7）、
asm.py 写"43 条"（实际 46）、test_link 写"53 项"（实际 50→52）——人工
grep 审计只能抓"旧数字残留"，抓不住"当场写下的新数字"（新数字没有旧
参照物可对）。本脚本把对账自动化，与 test_cpu 的 AST 跨包边护栏同构：
口头承诺 → 机器执法。

三个数字来源，全部现算，脚本零手写数字：
  套件断言数   子进程实跑各套件，解析输出（复用 run_all.assertion_count）
  代码事实数   len(isa.MNEMONICS)、len(EXPECTED_EDGES)、len(run_all.TESTS)…
  文档现状     声明表的正则捕获组——只读声明过的位置

**声明表只核"必须活着的计数"**：历史快照（项目历程各站的"测试 430+266
项"、示例小节里的"44→46 条"）按房子规则保留原数，不声明、不触碰。
每条声明的 why 字段即"这是什么数"的文档。新增带计数的文档表述时，
在这里加一条声明——忘记加不会误报，但那条数字就回到了无人看守状态
（声明表因此也是"哪些计数必须活着"的清单）。

用法（项目根目录，发布仪式必跑）：python audit_counts.py
对账失败退出码非零。本脚本独立于 run_all 的 30 步——回归是每次动机器
的门槛，对账是发布前动作；实跑 9 套约 12 秒是必须的成本：对账对的是
"文档 vs 此刻的机器"，缓存或跳过都会让它退化成又一次人肉审计。

诚实的边界（本脚本管不到的，不假装覆盖）：
  · 代码内注释/文档串里的数字（如各文件首行的"46 条""9 套"）——声明表
    只扫四份门面文档（README、项目历程、指令手册、示例程序介绍）；代码
    注释的计数仍靠评审与人工 grep；
  · 未声明的文档表述——声明表是白名单不是全文扫描（历史快照必须豁免），
    新写的带计数句子若忘记加声明，就回到了无人看守状态。
  这两个死角正是"自动化护栏 + 人工评审"必须并存的原因。
"""
import re
import subprocess
import sys
from pathlib import Path

from CPU import isa
from CPU.test_cpu import EXPECTED_EDGES
import run_all

ROOT = Path(__file__).resolve().parent
DOCS = ["README.md", "汇编指令介绍.md", "programs/示例程序介绍.md", "项目历程.md"]
DOCS = [ROOT / d for d in DOCS]


def suite_counts():
    """实跑 9 套测试，取各套件断言总数（模块名 → 数）。"""
    env = {**__import__("os").environ, "PYTHONIOENCODING": "utf-8"}
    counts = {}
    for mod in run_all.TESTS:
        p = subprocess.run([sys.executable, "-m", mod], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", env=env)
        n = run_all.assertion_count(p.stdout)
        if n is None or p.returncode != 0:
            raise SystemExit(f"{mod} 未能取到断言数（returncode={p.returncode}）"
                             f"——先让测试绿，再对账")
        counts[mod] = n
    return counts


def build_claims(c):
    """声明表：(文档, 正则, 期望值列表, why)。正则每个 (\\d+) 捕获组依序对期望值。"""
    cpu, asm, lnk, alu = (c["CPU.test_cpu"], c["ASM.test_asm"],
                          c["ASM.test_link"], c["ALU.test_alu"])
    comb, seq, rf, pc, ram = (c["COMB.test_comb"], c["SEQ.test_seq"],
                              c["SEQ.test_register_file"], c["SEQ.test_pc"],
                              c["MEM.test_ram"])
    n_test, n_prog, n_foss = len(run_all.TESTS), len(run_all.PROGRAMS), len(run_all.FOSSILS)
    n_step = n_test + n_prog + n_foss
    mn, edges = len(isa.MNEMONICS), len(EXPECTED_EDGES)
    alu_wan = alu // 10000                     # "197 万"：万位向下取整
    R, M, P, H = DOCS
    return [
        # ---- README·结构清单 ----
        (R, r"`isa\.py` 统一双字节指令编码、(\d+) 种助记符", [mn], "助记符数"),
        (R, r"`test_cpu\.py` .*?（(\d+) 项断言）", [cpu], "test_cpu 断言数"),
        (R, r"`test_asm\.py` (\d+) 项", [asm], "test_asm 断言数"),
        (R, r"`test_link\.py` (\d+) 项", [lnk], "test_link 断言数"),
        (R, r"`test_alu\.py` 穷举测试（(\d+) 万项断言）", [alu_wan], "ALU 断言数（万）"),
        (R, r"跨包 import 仅 (\d+) 条", [edges], "跨包边数"),
        (R, r"示例程序 (\d+) 个（first~fifteenth 现任 (\d+) \+ 化石 (\d+)）",
         [n_prog + n_foss, n_prog, n_foss], "结构 programs/ 条"),
        (R, r"全量回归一键入口（(\d+) 套测试 \+ (\d+) 个程序 = (\d+) 步）",
         [n_test, n_prog + n_foss, n_step], "结构 run_all.py 条"),
        # ---- README·测试金字塔 ----
        (R, r"ALU (\d+) 万项穷举打底，向上 COMB (\d+)、SEQ (\d+)\+(\d+)\+(\d+)、MEM (\d+)",
         [alu_wan, comb, seq, rf, pc, ram], "金字塔：ALU/COMB/SEQ×3/MEM"),
        (R, r"CPU (\d+)、工具环 ASM (\d+)\+(\d+)", [cpu, asm, lnk], "金字塔：CPU/ASM"),
        # ---- README·运行命令区 ----
        (R, r"全量回归一键入口：(\d+) 套测试", [n_test], "run_all 测试套数"),
        (R, r"汇编器测试（(\d+) 项断言", [asm], "命令区 test_asm"),
        (R, r"链接器测试（(\d+) 项断言", [lnk], "命令区 test_link"),
        (R, r"ALU 穷举测试（约 \d+ 秒，(\d+) 万项断言）", [alu_wan], "命令区 ALU"),
        # ---- README·汇编器/链接器节 ----
        (R, r"指令与 isa 的 (\d+) 条一致", [mn], "指令数"),
        (R, r"编码差分\*\*（(\d+) 助记符）", [mn], "编码差分助记符数"),
        (R, r"test_link (\d+) 项之王", [lnk], "金标准段 test_link"),
        (R, r"python -m ASM\.test_link\s+# (\d+) 项断言（瞬时）", [lnk], "链接器 bash 块"),
        (R, r"python -m ASM\.test_asm\s+# (\d+) 项断言（瞬时）", [asm], "汇编器 bash 块"),
        # ---- README·文档地图 ----
        (R, r"汇编指令介绍\.md\)\*\* \| (\d+) 条指令逐条详解", [mn], "文档地图指令数"),
        # ---- 手册 ----
        (M, r"\*\*(\d+) 条指令\*\*", [mn], "手册总览指令数"),
        (M, r"\| (\d+) \+ (\d+) \+ (\d+) 项断言的测试护体", [cpu, asm, lnk], "手册源码索引"),
        # ---- 示例程序介绍·第十五小节（最新站的收尾句） ----
        (P, r"(\d+)\+(\d+)\+(\d+) 项全绿，(\d+) 程序回归零变化",
         [cpu, asm, lnk, n_prog + n_foss], "第十五站收尾句"),
        # ---- 项目历程·link.py 站（最新站行；路线图全账 12-22 自 README 迁入） ----
        (H, r"测试 (\d+)\+(\d+)\+(\d+) 项全绿、(\d+) 程序回归零变化——\*\*绑定",
         [cpu, asm, lnk, n_prog + n_foss], "项目历程 link.py 站"),
    ]


def check(claims, texts):
    """逐条对账并打印不过项，返回不过的条数。

    独立成函数：变异测试（把文档数字改错 / 把表述删掉，看声明会不会变红）
    在进程内喂改动过的 texts，走与正式运行同一段判据。
    """
    bad = 0
    for doc, pat, wants, why in claims:
        m = re.search(pat, texts[doc])
        name = f"{doc.name} · {why}"
        if not m:
            bad += 1
            print(f"  ✗ {name} —— 声明的表述已不存在（文档改了措辞？同步声明表）")
            continue
        gots = [int(g) for g in m.groups()]
        if gots != wants:
            bad += 1
            print(f"  ✗ {name} —— 文档 {'+'.join(map(str, gots))}，"
                  f"实数 {'+'.join(map(str, wants))}")
    return bad


def main():
    print("计数对账：实跑 9 套测试 + 现算代码事实 …", flush=True)
    c = suite_counts()
    for mod, n in c.items():
        print(f"  {mod:<24} {n}")
    claims = build_claims(c)
    texts = {d: d.read_text(encoding="utf-8") for d in DOCS}
    bad = check(claims, texts)
    n = len(claims)
    print(f"\n{n} 条计数声明，{n - bad} 过 {bad} 败")
    if bad:
        sys.exit(1)
    print("文档计数与机器实数一致 ✓")


if __name__ == "__main__":
    main()
