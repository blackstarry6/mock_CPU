"""计数对账：门面文档里的数字 vs 机器此刻的实数——数字不再经过人手。

由来（三次复发同一病）：README 曾自称"跨包 import 仅 6 条"（实际 7）、
asm.py 写"43 条"（实际 46）、test_link 写"53 项"（实际 50→52）——人工
grep 审计只能抓"旧数字残留"，抓不住"当场写下的新数字"（新数字没有旧
参照物可对）。本模块把对账自动化，与 test_cpu 的 AST 跨包边护栏同构：
口头承诺 → 机器执法。

谁来跑：run_all.py 收尾时调用 audit()。回归的前三段已经把各套件、各
程序实跑了一遍并拿到断言数，对账直接用这份"同一时刻"的实数，不另起
子进程。（它曾是独立脚本：自己重跑一遍测试约 12 秒，而且变成"发布前
才跑"——可三次前科都是开发中途写下的，发布时才拦就晚了。三轮评审②
后并入回归；中途开发想先跳过：python run_all.py --no-audit。）

三个数字来源，全部现算，本模块零手写数字：
  断言数     run_all 实跑所得（套件名 / 程序路径 → 断言总数）
  规模数     run_all 三张清单的长度（套件数 / 程序数 / 化石数），调用方传入
  代码事实数 len(isa.MNEMONICS)、len(EXPECTED_EDGES)、len(alu.OPS)、
             指令分类表 CATEGORIES 各类的条数
  文档现状   声明表的正则捕获组——只读声明过的位置

**声明表只核"必须活着的计数"**。按类别豁免——不声明、不触碰：
  · 历史快照：项目历程.md 整个文件不在扫描清单里；示例程序介绍里各站
    的收尾句、"44→46 条"这类当时账；
  · 化石的恒数：示例程序介绍里各程序的指令条数（98 条、547 条…）——
    化石永不修改，这些数不会漂；
  · 设计常量：8 位字宽、8 个寄存器——变了就不是这台机器。
**最新站的收尾句声明一站一换**：它守的是"新站的数字出生时有没有写
错"；此后任何改动让实数变了（加测试、加指令），那句就成了历史快照——
正确处置是把声明退役，不要去改快照里的数字（三轮评审③）。
每条声明的 why 字段即"这是什么数"的文档。新增带计数的文档表述时，在
build_claims 里加一条声明——忘记加不会误报，但那条数字就回到了无人
看守状态（声明表因此也是"哪些计数必须活着"的清单）。新指令同理：
必须归入 CATEGORIES 的某一类（或新建一类），audit() 核对分类表是否
恰好覆盖整张指令集，漏了就红并点名。

诚实的边界（本模块管不到的，不假装覆盖）：
  · 代码内注释/文档串里的数字——声明表只扫三份门面文档（README、指令
    手册、示例程序介绍）；代码注释的计数仍靠评审与人工 grep（本模块与
    run_all 自己的说明文档已去掉手写数字，别的文件管不到）；
  · 未声明的文档表述——声明表是白名单不是全文扫描（历史快照必须豁免），
    新写的带计数句子若忘记加声明，就回到了无人看守状态。
这两个死角正是"自动化护栏 + 人工评审"必须并存的原因。
"""
import re
from pathlib import Path

from ALU import alu
from CPU import isa
from CPU.test_cpu import EXPECTED_EDGES

ROOT = Path(__file__).resolve().parent
DOCS = [ROOT / d for d in ("README.md", "汇编指令介绍.md", "programs/示例程序介绍.md")]

# 指令分类表：与手册各节标题一一对应。某类的条数 = 该类助记符出现在
# isa.MNEMONICS 里的个数；全表的并集必须恰好等于整张指令集（audit() 核对）。
CATEGORIES = {
    "数据传送": ("LDI", "MOV", "LD", "ST", "LDX", "STX"),
    "算术逻辑": isa.ALU_OPS + isa.CARRY_OPS,
    "单目运算": isa.UN_OPS + isa.UN2_OPS,
    "绝对跳转": isa.JUMPS,
    "相对跳转": isa.JR_OPS,
    "相对调用": ("CALLR",),
    "栈操作": ("PUSH", "POP"),
    "子程序": ("CALLR", "CALL", "RET"),
    "相对寻址": ("LDR", "ADR"),
    "停机": ("HALT",),
}


def build_claims(c, n_test, n_prog, n_foss):
    """声明表：[(文档, 正则, 期望值列表, why)]，正则的每个 (\\d+) 捕获组依序对期望值。

    c 是 run_all 实跑所得的断言数（套件名或程序路径 → 数）；三个 n 是
    run_all 三张清单的长度。都由调用方传入——本模块不引用 run_all，免得
    两个文件互相引用。
    """
    cpu, asm, lnk, alu_n = (c["CPU.test_cpu"], c["ASM.test_asm"],
                            c["ASM.test_link"], c["ALU.test_alu"])
    comb, seq, rf, pc, ram = (c["COMB.test_comb"], c["SEQ.test_seq"],
                              c["SEQ.test_register_file"], c["SEQ.test_pc"],
                              c["MEM.test_ram"])
    tenth = c["programs/tenth_acceptance.py"]
    n_step = n_test + n_prog + n_foss
    mn, edges = len(isa.MNEMONICS), len(EXPECTED_EDGES)
    alu_wan = alu_n // 10000                   # "197 万"：万位向下取整
    cat = {k: sum(1 for m in ops if m in isa.MNEMONICS)
           for k, ops in CATEGORIES.items()}
    R, M, P = DOCS
    return [
        # ---- README·结构清单 ----
        (R, r"`isa\.py` 统一双字节指令编码、(\d+) 种助记符", [mn], "助记符数"),
        (R, r"`alu\.py` (\d+) 种运算", [len(alu.OPS)], "ALU 运算种数"),
        (R, r"`test_cpu\.py` .*?（(\d+) 项断言）", [cpu], "test_cpu 断言数"),
        (R, r"`test_asm\.py` (\d+) 项", [asm], "test_asm 断言数"),
        (R, r"`test_link\.py` (\d+) 项", [lnk], "test_link 断言数"),
        (R, r"`test_alu\.py` 穷举测试（(\d+) 万项断言）", [alu_wan], "ALU 断言数（万）"),
        (R, r"跨包 import 仅 (\d+) 条", [edges], "跨包边数"),
        (R, r"示例程序 (\d+) 个（first~fifteenth 现任 (\d+) \+ 化石 (\d+)）",
         [n_prog + n_foss, n_prog, n_foss], "结构 programs/ 条"),
        (R, r"全量回归一键入口（(\d+) 套测试 \+ (\d+) 个程序 = (\d+) 步）",
         [n_test, n_prog + n_foss, n_step], "结构 run_all.py 条"),
        # ---- README·架构节与测试金字塔 ----
        (R, r"前 (\d+) 条为机器与工具环既有边，第 (\d+) 条",
         [edges - 1, edges], "跨包边叙述（既有边数 / 第几条）"),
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
        # ---- 手册·总览与源码索引 ----
        (M, r"\*\*(\d+) 条指令\*\*", [mn], "手册总览指令数"),
        (M, r"\| (\d+) \+ (\d+) \+ (\d+) 项断言的测试护体", [cpu, asm, lnk], "手册源码索引"),
        # ---- 手册·各节标题的分类条数（加第 47 条指令时这些数也得跟着动） ----
        (M, r"数据传送（(\d+) 条）", [cat["数据传送"]], "手册·数据传送"),
        (M, r"算术逻辑（(\d+) 条）", [cat["算术逻辑"]], "手册·算术逻辑"),
        (M, r"单目运算（(\d+) 条）", [cat["单目运算"]], "手册·单目运算"),
        (M, r"跳转（绝对 (\d+) 条 \+ 相对 (\d+) 条）",
         [cat["绝对跳转"], cat["相对跳转"]], "手册·跳转（绝对/相对）"),
        (M, r"相对跳转族（(\d+) 条，0xC8", [cat["相对跳转"]], "手册·相对跳转族"),
        (M, r"相对调用（(\d+) 条，0xD0）", [cat["相对调用"]], "手册·相对调用"),
        (M, r"栈操作（(\d+) 条）", [cat["栈操作"]], "手册·栈操作"),
        (M, r"子程序（(\d+) 条）", [cat["子程序"]], "手册·子程序"),
        (M, r"相对寻址（(\d+) 条 ×", [cat["相对寻址"]], "手册·相对寻址"),
        # ---- 示例程序介绍·现行计数（各站收尾句是快照，不在此列） ----
        (P, r"tenth_acceptance\.py`，(\d+) 项断言三幕全过", [tenth], "tenth 断言数"),
        (P, r"ISA 编码格局定稿（(\d+) 条）", [mn], "示例·ISA 定稿条数"),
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


def audit(c, n_test, n_prog, n_foss):
    """给 run_all.py 收尾调用：现算实数 → 读三份文档 → 逐条对账，返回不过的条数。

    c、三个 n 的含义见 build_claims。分类覆盖自检不过另计一条失败——
    那意味着有指令没归入任何类，或分类表里写着指令集里没有的指令。
    """
    claims = build_claims(c, n_test, n_prog, n_foss)
    texts = {d: d.read_text(encoding="utf-8") for d in DOCS}
    bad = check(claims, texts)
    print(f"  {len(claims)} 条计数声明，{len(claims) - bad} 过 {bad} 败")
    named = {m for ops in CATEGORIES.values() for m in ops}
    loose = [m for m in isa.MNEMONICS if m not in named]
    ghost = sorted(named - set(isa.MNEMONICS))
    if loose or ghost:
        bad += 1
        print(f"  ✗ 指令分类表 —— 没有归类的指令 {loose or '无'}；"
              f"分类表里有而指令集没有的 {ghost or '无'}")
    return bad
