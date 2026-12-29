"""实验二：分页式虚拟存储器模拟（地址转换、缺页中断与 LRU 页面置换）。

模型说明：
1. 逻辑地址 = 页号 * 块长 + 页内偏移；
   绝对地址 = 主存块号 * 块长 + 页内偏移。
2. 每页固定对应一个磁盘块（块号 8 + 页号），用于换出时写回。
3. 访问的页不在主存时产生缺页中断；主存有空闲块时直接装入，
   否则淘汰 LRU 栈尾页面。
4. 被淘汰页若修改位为 1，则写回其磁盘块；否则不写回。
5. LRU 栈左端为最近使用页，右端为最久未使用页（下次淘汰对象）。

用法：
    python exp2.py
"""

import unicodedata
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

READ = "读"
WRITE = "写"


@dataclass(frozen=True)
class Instruction:
    """一条访存指令：操作类型与十进制逻辑地址。"""

    op: str
    logical_address: int


@dataclass(frozen=True)
class MemoryConfig:
    """虚拟存储器模拟参数。"""

    page_size: int
    num_pages: int
    num_frames: int
    disk_start_block: int
    initial_resident: Tuple[Tuple[int, int], ...]  # (页号, 块号)
    initial_modified: Tuple[int, ...]  # 初始已修改页号
    initial_lru: Tuple[int, ...]  # 最近使用 -> 最久未使用
    instructions: Tuple[Instruction, ...]


@dataclass
class PageTableEntry:
    """页表项：包含主存块号、有效位、修改位及对应的磁盘块号。"""

    page_no: int
    disk_block: int
    frame_no: Optional[int] = None
    valid: bool = False
    modified: bool = False


@dataclass
class AccessResult:
    """一次访存指令的执行结果，用于打印地址转换和缺页处理信息。"""

    instruction: Instruction
    page_no: int
    offset: int
    fault: bool
    frame_no: int
    physical_address: int
    victim_page: Optional[int] = None
    victim_frame: Optional[int] = None
    victim_modified: bool = False
    victim_disk_block: Optional[int] = None


# 实验参数：8 个逻辑页、4 个主存块、块长 1024 字节。
# 初始驻留：页 0 -> 块 2，页 1 -> 块 0，页 2 -> 块 3，块 1 空闲。
CONFIG = MemoryConfig(
    page_size=1024,
    num_pages=8,
    num_frames=4,
    disk_start_block=8,
    initial_resident=((0, 2), (1, 0), (2, 3)),
    initial_modified=(),
    initial_lru=(1, 0, 2),
    instructions=(
        Instruction(READ, 1024),   # 页1，偏移0，命中
        Instruction(WRITE, 2048),  # 页2，偏移0，命中并置修改位
        Instruction(READ, 3076),   # 页3，偏移4，缺页，用空闲块1
        Instruction(WRITE, 4108),  # 页4，偏移12，缺页，淘汰干净页0
        Instruction(READ, 1500),   # 页1，偏移476，命中
        Instruction(WRITE, 5130),  # 页5，偏移10，缺页，淘汰脏页2写回
        Instruction(READ, 4104),   # 页4，偏移8，命中
        Instruction(READ, 2052),   # 页2，偏移4，缺页，淘汰干净页3
        Instruction(WRITE, 4116),  # 页4，偏移20，命中并写
        Instruction(READ, 6150),   # 页6，偏移6，缺页，淘汰干净页1
        Instruction(READ, 3080),   # 页3，偏移8，缺页，淘汰脏页5写回
        Instruction(WRITE, 5120),  # 页5，偏移0，缺页，淘汰干净页2
        Instruction(WRITE, 6148),  # 页6，偏移4，命中并置修改位
        Instruction(READ, 4112),   # 页4，偏移16，命中
        Instruction(READ, 1024),   # 页1，偏移0，缺页，淘汰干净页3
        Instruction(WRITE, 7176),  # 页7，偏移8，缺页，淘汰脏页5写回
        Instruction(READ, 2048),   # 页2，偏移0，缺页，淘汰脏页6写回
        Instruction(WRITE, 2056),  # 页2，偏移8，命中并置修改位
    ),
)


def pad(text: str, width: int) -> str:
    """按终端显示宽度左对齐文本，全角字符按 2 列计算。"""
    display_width = sum(
        2 if unicodedata.east_asian_width(ch) in ("W", "F")
        else 1
        for ch in text
    )
    return text + " " * max(0, width - display_width)


def format_memory(memory: Sequence[Optional[int]]) -> str:
    """格式化主存数组，数组下标即主存块号。"""
    pages = ("空闲" if page is None else str(page) for page in memory)
    return "[" + ", ".join(pages) + "]"


def format_lru(stack: Sequence[int]) -> str:
    """格式化 LRU 栈，左端为最近使用页，右端为最久未使用页。"""
    return "[" + ", ".join(str(page) for page in stack) + "]"


class PagingSimulator:
    """虚拟存储器模拟器，维护页表、主存、LRU 栈与统计。"""

    def __init__(self, config: MemoryConfig) -> None:
        self.config = config
        self.page_table: List[PageTableEntry] = [
            PageTableEntry(page_no, config.disk_start_block + page_no)
            for page_no in range(config.num_pages)
        ]
        self.memory: List[Optional[int]] = [None] * config.num_frames
        self.lru_stack: List[int] = []
        self.fault_count = 0
        self.access_count = 0

        resident_pages: List[int] = []
        for page_no, frame_no in config.initial_resident:
            if not (
                0 <= page_no < config.num_pages
                and 0 <= frame_no < config.num_frames
            ):
                raise ValueError("初始驻留的页号或主存块号超出范围")
            if self.page_table[page_no].valid:
                raise ValueError(f"页 {page_no} 被重复放入主存")
            if self.memory[frame_no] is not None:
                raise ValueError(f"主存块 {frame_no} 被重复占用")

            entry = self.page_table[page_no]
            entry.valid = True
            entry.frame_no = frame_no
            entry.modified = page_no in config.initial_modified
            self.memory[frame_no] = page_no
            resident_pages.append(page_no)

        for page_no in config.initial_modified:
            if page_no not in resident_pages:
                raise ValueError(
                    f"初始已修改的页 {page_no} 必须驻留在主存中"
                )
        if (
            len(config.initial_lru) != len(resident_pages)
            or set(config.initial_lru) != set(resident_pages)
        ):
            raise ValueError("初始 LRU 栈必须恰好包含全部初始驻留页")
        self.lru_stack = list(config.initial_lru)

    def modified_pages(self) -> List[int]:
        """返回当前在主存中且修改位为 1 的页号列表。"""
        return [
            entry.page_no
            for entry in self.page_table
            if entry.valid and entry.modified
        ]

    def _touch(self, page_no: int) -> None:
        """将访问到的页移动到 LRU 栈左端（最近使用端）。"""
        self.lru_stack.remove(page_no)
        self.lru_stack.insert(0, page_no)

    def access(self, instruction: Instruction) -> AccessResult:
        """完成逻辑地址到绝对地址的转换。

        缺页时执行装入或 LRU 置换，并返回本步处理结果。
        """
        if instruction.op not in (READ, WRITE):
            raise ValueError(f"未知操作类型：{instruction.op}")
        logical_space = self.config.num_pages * self.config.page_size
        if not 0 <= instruction.logical_address < logical_space:
            raise ValueError(
                f"逻辑地址越界：{instruction.logical_address}"
            )

        page_no, offset = divmod(
            instruction.logical_address, self.config.page_size
        )
        self.access_count += 1
        entry = self.page_table[page_no]
        is_write = instruction.op == WRITE

        fault = not entry.valid
        victim_page: Optional[int] = None
        victim_frame: Optional[int] = None
        victim_modified = False
        victim_disk_block: Optional[int] = None

        if fault:
            self.fault_count += 1
            free_frame = next(
                (
                    index
                    for index, page in enumerate(self.memory)
                    if page is None
                ),
                None,
            )
            if free_frame is not None:
                frame_no = free_frame
            else:
                # 主存已满：选择 LRU 栈尾页作为淘汰页
                victim_page = self.lru_stack[-1]
                victim = self.page_table[victim_page]
                victim_frame = victim.frame_no
                victim_modified = victim.modified
                victim_disk_block = victim.disk_block
                assert victim_frame is not None

                self.memory[victim_frame] = None
                self.lru_stack.pop()
                victim.valid = False
                victim.frame_no = None
                victim.modified = False
                frame_no = victim_frame

            # 装入新页：写访问装入后修改位为 1，读访问为 0
            entry.valid = True
            entry.frame_no = frame_no
            entry.modified = is_write
            self.memory[frame_no] = page_no
            self.lru_stack.insert(0, page_no)
        else:
            frame_no = entry.frame_no
            assert frame_no is not None
            if is_write:
                entry.modified = True
            self._touch(page_no)

        physical_address = frame_no * self.config.page_size + offset
        return AccessResult(
            instruction=instruction,
            page_no=page_no,
            offset=offset,
            fault=fault,
            frame_no=frame_no,
            physical_address=physical_address,
            victim_page=victim_page,
            victim_frame=victim_frame,
            victim_modified=victim_modified,
            victim_disk_block=victim_disk_block,
        )


def print_page_table(simulator: PagingSimulator) -> None:
    """打印当前页表。"""
    print(
        pad("页号", 8)
        + pad("主存块号", 12)
        + pad("有效位", 10)
        + pad("修改位", 10)
        + "磁盘块号"
    )
    for entry in simulator.page_table:
        frame_text = str(entry.frame_no) if entry.valid else "-"
        print(
            pad(str(entry.page_no), 8)
            + pad(frame_text, 12)
            + pad("1" if entry.valid else "0", 10)
            + pad("1" if entry.modified else "0", 10)
            + str(entry.disk_block)
        )


def print_initial_state(simulator: PagingSimulator) -> None:
    """打印初始页表、主存数组和 LRU 栈。"""
    print("\n初始页表：")
    print_page_table(simulator)
    print(
        "\n初始主存数组（下标为主存块号）："
        + format_memory(simulator.memory)
    )
    print(
        "初始 LRU 栈（左端最近使用 -> 右端最久未使用）："
        + format_lru(simulator.lru_stack)
    )


def print_step(
    simulator: PagingSimulator,
    result: AccessResult,
    step_no: int,
) -> None:
    """打印单条指令的地址转换、缺页中断、页面调出/装入及当前状态。"""
    config = simulator.config
    instruction = result.instruction
    is_write = instruction.op == WRITE

    print(
        f"\n指令 {step_no}：{instruction.op} "
        f"逻辑地址 {instruction.logical_address}"
        f"（页号={result.page_no}，页内偏移={result.offset}）"
    )

    if result.fault:
        print(
            f"  缺页中断：*{result.page_no}"
            f"（页 {result.page_no} 不在主存）"
        )
        load_note = (
            "写操作，修改位=1" if is_write else "读操作，修改位=0"
        )
        if result.victim_page is not None:
            if result.victim_modified:
                print(
                    f"  调出页号：{result.victim_page}"
                    f"（主存块 {result.victim_frame} -> "
                    f"磁盘块 {result.victim_disk_block}）；"
                    "已修改，写回磁盘"
                )
            else:
                print(
                    f"  调出页号：{result.victim_page}"
                    f"（主存块 {result.victim_frame} -> "
                    f"磁盘块 {result.victim_disk_block}）；"
                    "未修改，不写回"
                )
            print(
                f"  装入页号：{result.page_no} -> "
                f"主存块 {result.frame_no}（{load_note}）"
            )
        else:
            print(
                f"  装入页号：{result.page_no} -> "
                f"空闲主存块 {result.frame_no}（{load_note}）"
            )
    else:
        action = (
            "写操作，修改位=1" if is_write else "读操作，修改位不变"
        )
        print(
            f"  命中：页 {result.page_no} 已在主存块 "
            f"{result.frame_no}（{action}）"
        )

    print(
        f"  地址转换：页号 {result.page_no}，"
        f"页内偏移 {result.offset} -> 主存块 {result.frame_no}，"
        f"绝对地址 = {result.frame_no} * {config.page_size} "
        f"+ {result.offset} = {result.physical_address}"
    )
    print("  当前主存数组：" + format_memory(simulator.memory))
    print(
        "  当前 LRU 栈（左端最近使用 -> 右端最久未使用）："
        + format_lru(simulator.lru_stack)
    )
    modified = simulator.modified_pages()
    print(
        "  已修改且在主存中的页："
        + (str(modified) if modified else "无")
    )


def print_summary(simulator: PagingSimulator) -> None:
    """打印最终主存内容、LRU 栈、最终页表和缺页统计。"""
    num_frames = simulator.config.num_frames
    print("\n" + "=" * 64)
    print("最终结果")
    print(
        "执行最后一条指令后主存中的页面号"
        f"（按主存块 0..{num_frames - 1} 排列）："
        + format_memory(simulator.memory)
    )
    print(
        "LRU 栈内容（左端最近使用 -> 右端最久未使用）："
        + format_lru(simulator.lru_stack)
    )
    modified = simulator.modified_pages()
    print(
        "最终已修改且仍在主存中的页："
        + (str(modified) if modified else "无")
    )

    print("\n最终页表：")
    print_page_table(simulator)

    fault_rate = (
        simulator.fault_count / simulator.access_count * 100
        if simulator.access_count
        else 0.0
    )
    print(f"\n缺页次数：{simulator.fault_count}")
    print(f"指令总数：{simulator.access_count}")
    print(
        f"缺页率：{simulator.fault_count}/{simulator.access_count} = "
        f"{fault_rate:.2f}%"
    )


def main() -> None:
    config = CONFIG
    simulator = PagingSimulator(config)
    max_address = config.num_pages * config.page_size - 1

    print("=" * 64)
    print(
        "实验二：分页式虚拟存储器模拟"
        "（地址转换、缺页中断与 LRU 置换）"
    )
    print(
        f"页数={config.num_pages}，主存块数={config.num_frames}，"
        f"块长={config.page_size} 字节，逻辑地址范围=0..{max_address}"
    )
    print(
        f"磁盘位置：页 p 对应磁盘块 {config.disk_start_block} + p；"
        "LRU 淘汰栈尾页，修改位为 1 的淘汰页写回其磁盘块。"
    )
    print("=" * 64)

    print_initial_state(simulator)
    for step_no, instruction in enumerate(
        config.instructions, start=1
    ):
        result = simulator.access(instruction)
        print_step(simulator, result, step_no)
    print_summary(simulator)


if __name__ == "__main__":
    main()
