"""8 位 CPU 整机：部件接线 + 一拍一条指令的执行引擎。

"一拍"是对机器周期的抽象：取指、译码、执行、PC 更新在一拍内完成
（行为级 RAM 允许一拍内组合读两个字节；真机每拍只能访存一次）。
一拍内严格走时序纪律：读旧值 → 组合计算 → d()/write() 声明 →
clk.tick() 统一提交——同拍一致性由结构保证。

硬件栈（CALL/RET 用）：SP 是普通 8 位寄存器，空栈时 SP=0xFC；PUSH 即
"SP 先减 1（经减法器，回绕）、再写 mem[SP]"，POP 即"先读 mem[SP]、
SP 再加 1"——栈从 0xFB 向下生长，与数据区相向而行（相遇即溢出，
无保护，与真实 8 位机一致）。空栈定在 0xFC 是"端口/栈分家"：
0xFC~0xFF 是 I/O 阁楼（键盘 0xFC / 回车 0xFD / 控制台 0xFE / 0xFF
预留），栈从阁楼下方向下生长、永不路过端口——旧布局空栈=0、栈从
0xFF 下来，第 2 层恰好压住 0xFE（tenth_acceptance 的花絮现场）。

HALT 的语义是"停时钟"：仿真层布尔标志，不经时钟纪律。
"""
from ALU.alu import alu
from ALU.full_adder import add8, sub8
from SEQ.dff import DFlipFlop, Clock
from SEQ.pc import ProgramCounter
from SEQ.register import Register
from SEQ.register_file import RegisterFile
from MEM.ram import RAM
from . import isa, control


class CPU:
    def __init__(self, program=None, base=0):
        self.clk = Clock()
        self.pc = ProgramCounter()
        self.rf = RegisterFile()
        self.ram = RAM()
        self.flag_z, self.flag_n = DFlipFlop(), DFlipFlop()
        self.flag_c, self.flag_v = DFlipFlop(), DFlipFlop()
        self.sp = Register("SP", init=0xFC)       # 栈指针：空栈=0xFC（I/O 阁楼下，见模块注释）
        self.halted = False
        self.instr_count = 0
        if program:
            self.ram.load_program(program, base)
        self.clk.attach(self.pc, self.rf, self.ram, self.sp,
                        self.flag_z, self.flag_n, self.flag_c, self.flag_v)

    # ---- 状态观察（组合读） ----

    def flags(self):
        return {"Z": self.flag_z.q, "N": self.flag_n.q,
                "C": self.flag_c.q, "V": self.flag_v.q}

    def state(self):
        """整机状态快照（调试/测试用）。"""
        return {
            "pc": self.pc.value,
            "sp": self.sp.value,
            "regs": [self.rf.read(i) for i in range(8)],
            "flags": self.flags(),
            "halted": self.halted,
            "instrs": self.instr_count,
        }

    # ---- 执行 ----

    def step(self):
        """执行一条指令（取指→译码→执行→PC→统一提交）。已停机返回 False。"""
        if self.halted:
            return False
        # ① 取指：组合读两个字节（统一双字节格式）
        op = self.ram.read(self.pc.value)
        arg = self.ram.read(self.pc.value + 1)
        # ② 译码：ISA 字段 + 控制信号
        name, reg, other = isa.decode(op, arg)
        sig = control.signals(name)
        # ③ 执行：取操作数 → ALU/直通 → 声明写
        result, fl = self._pick_a(sig, reg, other), None
        if sig.alu_op is not None:
            b = self._pick_b(sig, other)
            result, fl = alu(sig.alu_op, result, b, self._carry_in(sig))
            if sig.flags:
                self._stage_flags(fl, sig.flags)
        if sig.dest == "RF":
            self.rf.write(reg, result)
        elif sig.dest == "MEM":
            self.ram.write(other, result)
        elif sig.dest == "PUSH":          # 压栈即写：声明 SP-1 并写新栈顶
            sp_new = sub8(self.sp.value, 1)[0]
            self.ram.write(sp_new, result)
            self.sp.d(sp_new)
        elif sig.dest == "MEM_IND":       # 寄存器间接写：读指针寄存器 → 当地址
            self.ram.write(self.rf.read(other & 7), result)
        # ④ PC 下一拍：停机 / 子程序 / 跳转 / 顺序 +2（经加法器，255 回绕）
        if sig.jump == "HALT":
            self.halted = True
            return False
        elif sig.jump in ("CALL", "RCALL"):
            ret, _, _ = add8(self.pc.value, 2)        # 返回地址 = 调用的下一条
            sp_new, _, _ = sub8(self.sp.value, 1)     # SP-1（深溢出才回绕，无保护）
            self.ram.write(sp_new, ret)               # 声明压栈
            self.sp.d(sp_new)                         # 声明栈指针前移
            if sig.jump == "RCALL":                  # 相对调用：目标 = 下一条 + 偏移
                self.pc.load(add8(ret, other)[0])     # 补码偏移：加法器不必知道正负
            else:
                self.pc.load(other)                   # 声明跳入子程序（绝对）
        elif sig.jump == "RET":
            ret = self.ram.read(self.sp.value)        # 组合读当前栈顶（旧值）
            sp_new, _, _ = add8(self.sp.value, 1)     # SP+1
            self.sp.d(sp_new)
            self.pc.load(ret)                         # 沿记下的路回家
        elif sig.jump is not None and control.condition_met(sig.jump, self.flags()):
            if sig.jump.startswith("RJ"):                 # 相对跳转：目标 = 下一条 + 偏移
                nxt, _, _ = add8(self.pc.value, 2)
                self.pc.load(add8(nxt, other)[0])         # 补码偏移：加法器不必知道正负
            else:
                self.pc.load(other)
        else:
            nxt, _, _ = add8(self.pc.value, 2)
            self.pc.load(nxt)
        # ⑤ 统一提交
        self.clk.tick()
        self.instr_count += 1
        return True

    def run(self, max_instr=10000, trace=False):
        """执行到 HALT 或指令数上限（防死循环）。返回 (执行指令数, 是否正常停机)。"""
        n = 0
        while n < max_instr:
            if trace:
                op = self.ram.read(self.pc.value)
                arg = self.ram.read(self.pc.value + 1)
                print(f"[{self.pc.value:3d}] {isa.disasm(op, arg):<15} "
                      f"regs={[self.rf.read(i) for i in range(8)]} {self.flags()}")
            if not self.step():
                break
            n += 1
        return n, self.halted

    # ---- 内部：操作数选择与标志登记 ----

    def _pick_a(self, sig, reg, other):
        if sig.a_from == "IMM":
            return other
        if sig.a_from == "MEM":
            return self.ram.read(other)
        if sig.a_from == "RF_SELF":
            return self.rf.read(reg)
        if sig.a_from == "RF_OTHER":
            return self.rf.read(other & 7)
        if sig.a_from == "POP":           # 弹栈即取数：读旧栈顶，声明 SP+1
            value = self.ram.read(self.sp.value)
            self.sp.d(add8(self.sp.value, 1)[0])
            return value
        if sig.a_from == "REG_IND":       # 寄存器间接读：读指针寄存器 → 当地址
            return self.ram.read(self.rf.read(other & 7))
        if sig.a_from == "PC_REL":        # PC 相对取数：mem[下一条+偏移]
            return self.ram.read(self._rel(other))
        if sig.a_from == "PC_ADDR":       # PC 相对取址：下一条+偏移 本身（不碰内存）
            return self._rel(other)
        return None

    def _rel(self, off):
        """相对量 → 绝对地址：下一条指令地址 + 带符号偏移。

        JR/CALLR/LDR/ADR 四族共用同一数学——补码偏移进 8 位加法器，
        回绕由加法器掩码天然完成，加法器不必知道正负。
        """
        nxt, _, _ = add8(self.pc.value, 2)
        return add8(nxt, off)[0]

    def _pick_b(self, sig, other):
        if sig.b_from == "ONE":
            return 1
        if sig.b_from == "RF_OTHER":
            return self.rf.read(other & 7)
        return 0

    def _carry_in(self, sig):
        """加法器进位输入的 3 选 1（微码 c_from 字段）。

        ZERO→0 / ONE→1（SUB 补码的 +1）/ FLAG→C 标志：标志寄存器的
        Q 输出回馈到 ALU 进位口，进位得以跨指令接力。读的是 q 旧值
        ——本指令的新标志要等 clk.tick() 提交，所以"ADD 低字节 /
        ADC 高字节"天然取到上一次的进位。
        """
        if sig.c_from == "FLAG":
            return self.flag_c.q
        return 1 if sig.c_from == "ONE" else 0

    def _stage_flags(self, fl, which=True):
        """登记标志：True=四位置新；"ZN"=只写 Z/N（INC/DEC 的"C 保持"）。

        不调 d() 就是不声明，tick() 时该 DFF 原样保持——与真机"控制器
        不置位标志位的写使能"同构。C 保持后，进位链中间可以安全地
        步进指针/计数（x86 的 INC 保全 CF、6502 的 INX 不碰 C 同款）。
        """
        self.flag_z.d(fl["Z"])
        self.flag_n.d(fl["N"])
        if which != "ZN":
            self.flag_c.d(fl["C"])
            self.flag_v.d(fl["V"])


if __name__ == "__main__":
    # 演示：1+2+...+5 = 15（累加循环，带指令跟踪）
    prog = (isa.I_LDI(0, 5) + isa.I_LDI(1, 0) +
            isa.I_ALU("ADD", 1, 0) +     # 0x04: R1 += R0
            isa.I_UN("DEC", 0) +         # 0x06
            isa.I_JMP("JNZ", 0x04) +     # 0x08
            isa.I_HALT())                # 0x0A
    cpu = CPU(prog)
    n, halted = cpu.run(trace=True)
    print(f"\n执行 {n} 条指令，停机={halted}，R1={cpu.rf.read(1)}（期望 15）")
