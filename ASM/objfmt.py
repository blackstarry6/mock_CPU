"""目标模块格式（.om = object module，OS/360 原词）：可重定位字节 + 随行账本。

COFF 三件套的教学缩影，刻意最小化。一个模块四件：
  code    模块映像字节（未解析处填 0 占位）——"可以搬家"的主体
  symbols 导出符号表：标号 → 模块内偏移——库随行的通讯录（本版全公开，
          local/global 可见性是 1983 行的深化，远期）
  refs    外部引用清单：Ref(at, sym)——"我的第 at 字节要填 sym 的最终地址"
  relocs  本模块绝对引用的修复点：at 清单——"我的第 at 字节装着模块内
          偏移，搬家后请加基址"——改写说明书

判据速记（谁进哪张表；四类操作数四种待遇）：
  绝对指令 × 本模块标号 → relocs（链接时 +基址——加法不覆盖）
  绝对指令 × 外部标号   → refs（占位 0，链接时 +解析地址）
  相对指令（JR/CALLR/LDR/ADR）→ 不进表：偏移在同模块内算死，字节原样——
    PIC 的构建时活证据（fourteenth 在运行时证明过的事，这里用账本复验）
  手写数字（非标号）    → 不进表：写的人说了算（端口号 0xFE 等）

序列化为 JSON 文本——打开即读，延续"一切可检查"；真实 .o 是二进制
ELF/COFF（按手册解码、工具才能读），本格式不冒充 .o 免得扩展名撒谎。
"""
import json
from collections import namedtuple

Ref = namedtuple("Ref", "at sym")   # at=操作数字节的模块内偏移，sym=引用的符号名


class ObjModule:
    """一个目标模块：字节 + 两张账（refs 外部欠账 / relocs 搬家说明）。"""

    def __init__(self, name, code, symbols, refs, relocs):
        self.name = str(name)
        self.code = [b & 0xFF for b in code]
        self.symbols = dict(symbols)
        self.refs = [Ref(int(a), str(s)) for a, s in refs]
        self.relocs = [int(a) for a in relocs]

    def to_dict(self):
        return {"name": self.name, "code": list(self.code),
                "symbols": self.symbols,
                "refs": [[r.at, r.sym] for r in self.refs],
                "relocs": list(self.relocs)}

    @classmethod
    def from_dict(cls, d):
        return cls(d["name"], d["code"], d["symbols"], d["refs"], d["relocs"])

    def to_json(self):
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=1)

    @classmethod
    def from_json(cls, text):
        return cls.from_dict(json.loads(text))

    def __eq__(self, other):
        return isinstance(other, ObjModule) and self.to_dict() == other.to_dict()

    def __repr__(self):
        return (f"ObjModule({self.name!r}, {len(self.code)}B, "
                f"symbols={len(self.symbols)}, refs={len(self.refs)}, "
                f"relocs={len(self.relocs)})")


def save(module, path):
    """落盘 .om 文件——"分发"动作的物质形态（dec_io 从文本库变字节库）。"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(module.to_json())


def load(path):
    with open(path, encoding="utf-8") as f:
        return ObjModule.from_json(f.read())
