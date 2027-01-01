"""预览或更新一个任务。完成需要已有证据。"""
import sys
sys.dont_write_bytecode = True
from kit import cli, entry, STATES
from transition import change

def main():
    p = cli(__doc__)
    p.add_argument('task', help='任务号，例如 T-001')
    p.add_argument('--state', choices=STATES, required=True, help='新状态')
    for flag, tip in [('owner', '负责人'), ('note', '说明或阻塞原因'), ('evidence', '验收记录相对路径'), ('next', '下一动作'), ('focus', '更新后的焦点，任务号或无')]:
        p.add_argument('--' + flag, help=tip)
    p.add_argument('--apply', action='store_true', help='实际写入')
    return change(p.parse_args())

if __name__ == '__main__':
    entry(main)
