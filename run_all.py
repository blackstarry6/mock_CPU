"""全量回归顶层入口：全部测试套件 + 全部示例程序 + 计数对账，一键跑完、如实报告。

评审建议③落地（12-21）：pytest 对本项目是静默空跑（测试都挂在 `if __name__`
下、不按 pytest 收集惯例命名）——本文件是诚实的替代入口：真跑、真数、
失败真退非零。动机器文件后 `python run_all.py` 一条命令即全量回归。

四段与判据（诚实优先）：
  ① 测试套件        returncode 硬判——套件自带 sys.exit(1)，崩/挂/错全抓
  ② 示例程序        returncode 只能抓崩溃/异常退出；账本型程序失败签名 =
  ③ 教学化石        "失败"二字（N 例失败 ✗ / N 组失败 ✗ / N 项失败 ✗——
                    逐幕失败也要抓，fourth_v3 失败打在第一幕、尾部只剩收官
                    叙事）：任意位置 "失败 ✗" 连写为账本失败，末 3 行内含
                    "失败"为终审判决。注意"成功输出里的叙事 ✗"是真实存在
                    的类：ninth v1.x 立此存照"bug 确认 ✗"、fourth_v3 冻结
                    记录"✗ [v2 冻结记录]"——它们不含"失败"二字（立此判据
                    时对当时全部程序的成功输出实证零出现，此后每个新程序
                    照此核过），故不作数；纯目测层（first/second 的"期望
                    120"、seventh 的胜负文本）仍以人眼对账为准——run_all
                    不假装替代它没做的事。
  化石版本同样计入门槛：若未来机器演化弄断了某化石，回归要当场红出来，
  由人显式决定"修复建新版本"——漂移必须是看得见的决定（同跨包边护栏）。
  ④ 计数对账        文档里的数字 vs ①②③ 刚跑出的实数（声明表在
                    audit_counts.py）。由本文件收尾调用——实数就在手边，
                    不另跑一遍；对账不过同样退非零：三次计数漂移的前科都
                    是开发中途写下的，发布时才拦就晚了（三轮评审②）。
                    中途开发想先跳过：python run_all.py --no-audit

本文件的说明与输出不带手写计数：套件数、程序数、步数一律从下面三张
清单现算（反漂移的入口自己先不漂——三轮评审④）。

技术注：子进程一律用 sys.executable（直接敲 python 是商店 stub）；
PYTHONIOENCODING=utf-8 钉给子进程——✗(U+2717) 不在 GBK，管道编码
随环境漂移时子进程会当场 UnicodeEncodeError，环境运气变结构保证。
"""
import os
import re
import subprocess
import sys
import time

TESTS = ["CPU.test_cpu", "ASM.test_asm", "ASM.test_link", "ALU.test_alu",
         "COMB.test_comb", "SEQ.test_seq", "SEQ.test_register_file",
         "SEQ.test_pc", "MEM.test_ram"]

PROGRAMS = ["programs/first_program.py", "programs/second_hello.py",
            "programs/third_screen.py", "programs/fourth_multibyte.py",
            "programs/fifth_division.py", "programs/sixth_munch.py",
            "programs/seventh_corewar.py", "programs/eighth_echo.py",
            "programs/ninth_snake.py", "programs/tenth_acceptance.py",
            "programs/eleventh_guess.py", "programs/twelfth_jr.py",
            "programs/thirteenth_callr.py", "programs/fourteenth_reladdr.py",
            "programs/fifteenth_linker.py"]

FOSSILS = ["programs/fourth_multibyte_v2.py", "programs/fourth_multibyte_v3.py",
           "programs/sixth_munch_v2.py", "programs/ninth_snake_v1_1.py",
           "programs/ninth_snake_v1_2.py", "programs/ninth_snake_v1_3.py"]


def assertion_count(stdout):
    """从套件输出取断言总数——取末次匹配：套件先打流水账、总账在最后一行。

    每一步的这个数由 main 收进 counts，第④段对账拿它当"此刻的实数"。
    """
    m = re.findall(r"(\d+) 项断言", stdout or "")
    return int(m[-1]) if m else None


def _run(label, argv, failures):
    """跑一步并判定，返回它的断言总数（取不到为 None，由对账段决定怎么办）。"""
    print(f"  运行中：{label} ...", flush=True)      # 先挂进度再跑：若挂死，frontier 在此
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    p = subprocess.run([sys.executable, *argv], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", env=env)
    n = assertion_count(p.stdout)
    count = f"（{n} 项断言）" if n is not None else ""
    verdict = [l for l in (p.stdout or "").splitlines() if l.strip()][-3:]
    if p.returncode != 0 or re.search(r"失败\s*✗", p.stdout or "") \
            or any("失败" in l for l in verdict):
        failures.append(label)
        tail = (p.stdout or "").strip().splitlines()[-8:] or []
        print(f"  ✗ {label}{count} —— returncode={p.returncode}")
        for line in tail:
            print(f"      | {line}")
        err = (p.stderr or "").strip().splitlines()[-8:]
        if err:
            print("      | stderr 尾部：")
            for line in err:
                print(f"      | {line}")
    else:
        print(f"  ✓ {label} {count}")
    return n


def main():
    t0 = time.time()
    failures, counts = [], {}
    print("① 测试套件（returncode 硬判）")
    for mod in TESTS:
        counts[mod] = _run(mod, ["-m", mod], failures)
    print(f"② 示例程序（现任 {len(PROGRAMS)}——returncode + 失败签名扫描）")
    for prog in PROGRAMS:
        counts[prog] = _run(prog, [prog], failures)
    print("③ 教学化石（历史版本照跑，同门槛）")
    for prog in FOSSILS:
        counts[prog] = _run(prog, [prog], failures)

    print("④ 计数对账（文档里的数字 vs 上面刚跑出的实数）")
    if "--no-audit" in sys.argv[1:]:
        audit_bad, audit_note = 0, "计数对账已跳过（--no-audit）"
        print("  已跳过（--no-audit）")
    elif any(counts[mod] is None for mod in TESTS):
        audit_bad, audit_note = 0, "计数对账未做（有套件没跑出断言数）"
        print("  未对账：有测试套件没跑出断言数——先让测试绿")
    else:
        import audit_counts
        audit_bad = audit_counts.audit(counts, len(TESTS), len(PROGRAMS), len(FOSSILS))
        audit_note = f"计数对账 {audit_bad} 败"

    dt = time.time() - t0
    n = len(TESTS) + len(PROGRAMS) + len(FOSSILS)
    print(f"\n{n} 步全量回归，{n - len(failures)} 过 {len(failures)} 败；{audit_note}，用时 {dt:.1f}s")
    if failures:
        print("失败：", "、".join(failures))
    if audit_bad:
        print("数字漂移：改文档里的数字；新写的带计数句子要在 audit_counts.py 的声明表里加一条")
    if failures or audit_bad:
        sys.exit(1)
    print("全量回归绿 ✓")


if __name__ == "__main__":
    main()
