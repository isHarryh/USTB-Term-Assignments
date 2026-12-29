"""实验一：单处理器非抢占式动态优先数调度算法模拟。

调度规则：
1. 优先数越大，优先级越高；优先数相同时按初始进程顺序靠前者优先。
2. 每轮选择一个就绪进程运行 1 个时间单位，运行期间不被抢占。
3. 每轮运行结束后，被选进程的优先数减 1、剩余运行时间减 1。
4. 剩余时间为 0 时进程完成并退出就绪队列，否则重新回到就绪队列。

用法：
    python exp1.py
"""

import unicodedata
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

READY = "就绪"
RUNNING = "运行"
FINISHED = "完成"

ProcessSpec = Tuple[str, int, int]

# 实验参数：6 个进程，(进程名, 初始优先数, 要求运行时间)
PROCESSES: Tuple[ProcessSpec, ...] = (
    ("P1", 8, 4),
    ("P2", 10, 3),
    ("P3", 7, 5),
    ("P4", 9, 2),
    ("P5", 8, 3),
    ("P6", 7, 2),
)


@dataclass
class PCB:
    """进程控制块，保存进程标识、优先数、运行时间与状态。"""

    name: str
    initial_priority: int
    required_time: int
    order: int
    priority: int = field(init=False)
    remaining_time: int = field(init=False)
    state: str = READY
    finish_round: Optional[int] = None

    def __post_init__(self) -> None:
        self.priority = self.initial_priority
        self.remaining_time = self.required_time


def pad(text: str, width: int) -> str:
    """按终端显示宽度左对齐文本，全角字符按 2 列计算。"""
    display_width = sum(
        2 if unicodedata.east_asian_width(ch) in ("W", "F")
        else 1
        for ch in text
    )
    return text + " " * max(0, width - display_width)


def scheduling_key(pcb: PCB) -> Tuple[int, int]:
    """返回排序键：优先数降序，同优先数按初始顺序升序。"""
    return (-pcb.priority, pcb.order)


def format_pcb(pcb: PCB) -> str:
    """格式化单个 PCB 的运行后状态。"""
    return (
        f"{pcb.name}(优先数={pcb.priority}, "
        f"剩余时间={pcb.remaining_time}, 状态={pcb.state})"
    )


def format_queue(queue: Sequence[PCB]) -> str:
    """格式化当前就绪队列，队首为下一轮将被选中的进程。"""
    if not queue:
        return "空"
    return " -> ".join(
        f"{pcb.name}(优先数={pcb.priority}, "
        f"剩余={pcb.remaining_time})"
        for pcb in queue
    )


def print_initial_state(
    processes: Sequence[PCB], ready: Sequence[PCB]
) -> None:
    """打印初始 PCB 状态表和初始就绪队列。"""
    print("初始 PCB 状态：")
    print(
        pad("进程", 8)
        + pad("初始优先数", 14)
        + pad("要求运行时间", 16)
        + "状态"
    )
    for pcb in processes:
        print(
            pad(pcb.name, 8)
            + pad(str(pcb.initial_priority), 14)
            + pad(str(pcb.required_time), 16)
            + pcb.state
        )
    print(f"\n初始就绪队列：{format_queue(ready)}")


def simulate(processes: List[PCB]) -> Tuple[List[str], int]:
    """执行非抢占式动态优先数调度，并逐轮打印调度信息。"""
    ready = sorted(processes, key=scheduling_key)
    schedule: List[str] = []
    round_no = 0

    while ready:
        round_no += 1
        current = ready.pop(0)
        current.state = RUNNING

        # 运行一个时间单位：优先数和剩余运行时间同时减 1
        current.priority -= 1
        current.remaining_time -= 1

        if current.remaining_time == 0:
            current.state = FINISHED
            current.finish_round = round_no
            outcome = "运行结束，进程完成"
        else:
            current.state = READY
            ready.append(current)
            outcome = "运行结束，回到就绪队列"

        ready.sort(key=scheduling_key)
        schedule.append(current.name)

        print(f"\n第 {round_no} 轮")
        print(f"  选中进程：{current.name}")
        print(f"  运行后 PCB：{format_pcb(current)}（{outcome}）")
        print(f"  当前就绪队列：{format_queue(ready)}")

    return schedule, round_no


def print_summary(
    processes: Sequence[PCB], schedule: Sequence[str]
) -> None:
    """打印调度序列、完成顺序和各进程结束轮次。"""
    print("\n" + "=" * 64)
    print(f"全部进程运行结束，共 {len(schedule)} 轮。")
    print("调度序列：")
    print("  " + " -> ".join(schedule))

    completion_order = sorted(
        processes, key=lambda pcb: pcb.finish_round
    )
    order_text = " -> ".join(pcb.name for pcb in completion_order)
    print("进程完成顺序：" + order_text)

    print("\n各进程结束轮次与最终状态：")
    print(
        pad("进程", 8)
        + pad("初始优先数", 14)
        + pad("要求运行时间", 16)
        + pad("结束轮次", 12)
        + pad("最终优先数", 14)
        + "最终剩余时间"
    )
    for pcb in processes:
        print(
            pad(pcb.name, 8)
            + pad(str(pcb.initial_priority), 14)
            + pad(str(pcb.required_time), 16)
            + pad(str(pcb.finish_round), 12)
            + pad(str(pcb.priority), 14)
            + str(pcb.remaining_time)
        )


def main() -> None:
    processes = [
        PCB(name, priority, run_time, order)
        for order, (name, priority, run_time) in enumerate(PROCESSES)
    ]

    print("=" * 64)
    print("实验一：单处理器非抢占式动态优先数调度算法模拟")
    print(
        "调度规则：优先数越大越先运行；优先数相同按初始进程顺序选择；"
        "每轮运行 1 个时间单位，运行后优先数减 1、剩余时间减 1。"
    )
    print("=" * 64)

    initial_queue = sorted(processes, key=scheduling_key)
    print_initial_state(processes, initial_queue)
    schedule, _ = simulate(processes)
    print_summary(processes, schedule)


if __name__ == "__main__":
    main()
