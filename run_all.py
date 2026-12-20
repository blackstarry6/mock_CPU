"""全量回归顶层入口：9 套测试 + 全部示例程序，一键跑完、如实报告。

评审建议③落地：pytest 对本项目是静默空跑（测试都挂在 `if __name__`
下、不按 pytest 收集惯例命名）——本文件是诚实的替代入口：真跑、
真数、失败真退非零。发布/动机器文件后 `python run_all.py` 一条
命令即全量回归。

判据分层（诚实优先）：
  测试层（9 套）    returncode 硬判——套件自带 sys.exit(1)，崩/挂/错全抓
  示例层（15 任 + 化石 6）returncode 只能抓崩溃/异常退出；账本型程序
                   失败签名 = "失败"二字（N 例失败 ✗ / N 组失败 ✗ /
                   N 项失败 ✗——逐幕失败也要抓，fourth_v3 失败打在第一幕、
                   尾部只剩收官叙事）：任意位置 "失败 ✗" 连写为账本失败，
                   末 3 行内含 "失败" 为终审判决。注意"成功输出里的叙事
                   ✗"是真实存在的类：ninth v1.x 立此存照"bug 确认 ✗"、
                   fourth_v3 冻结记录"✗ [v2 冻结记录]"——它们不含"失败"
                   二字（20 程序成功输出实证零出现），故不作数；纯目测层
                   （first/second 的"期望 120"、seventh 的胜负文本）仍以
                   人眼对账为准——run_all 不假装替代它没做的事。
化石版本同样计入门槛：若未来机器演化弄断了某化石，回归要当场红出来，
由人显式决定"修复建新版本"——漂移必须是看得见的决定（同跨包边护栏）。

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

    独立成函数供 audit_counts.py 复用：文档计数对账与本入口读同一个数，
    两处各解析一遍就可能各错一遍（计数漂移的又一个入口）。
    """
    m = re.findall(r"(\d+) 项断言", stdout or "")
    return int(m[-1]) if m else None


def _run(label, argv, failures):
    print(f"  运行中：{label} ...", flush=True)      # 先挂进度再跑：若挂死， frontier 在此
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


def main():
    t0 = time.time()
    failures = []
    print("① 测试套件（returncode 硬判）")
    for mod in TESTS:
        _run(mod, ["-m", mod], failures)
    print("② 示例程序（现任 15——returncode + 失败签名扫描）")
    for prog in PROGRAMS:
        _run(prog, [prog], failures)
    print("③ 教学化石（历史版本照跑，同门槛）")
    for prog in FOSSILS:
        _run(prog, [prog], failures)
    dt = time.time() - t0
    n = len(TESTS) + len(PROGRAMS) + len(FOSSILS)
    print(f"\n{n} 步全量回归，{n - len(failures)} 过 {len(failures)} 败，用时 {dt:.1f}s")
    if failures:
        print("失败：", "、".join(failures))
        sys.exit(1)
    print("全量回归绿 ✓")


if __name__ == "__main__":
    main()
