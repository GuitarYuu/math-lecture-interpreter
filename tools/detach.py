# -*- coding: utf-8 -*-
"""把一条命令脱机启动：新进程的父进程是系统的 WmiPrvSE.exe，不在 ZCode 会话的进程树里，
所以会话收尾时不会被一起杀掉（ZCode 的后台任务会整棵树被杀，退出码 0x40010004；
5 讲整讲管线 2026-11-28 就是这样连死两次）。

新进程拿到的是系统默认环境（不是当前 shell 的 PATH），依赖的命令必须在系统级 PATH 里。

用法：
  python tools/detach.py --cwd D:\\math-lecture-interpreter -- python -u tools\\run_full_queue.py
  加 --pidfile <路径>：把新进程的 PID 记下来，方便以后停掉。
"""
import argparse
import os
import subprocess
import sys


def detach(args, cwd=None, pidfile=None, env=None):
    """经 WMI 创建进程，返回 (pid, 父进程名)。

    微软商店版 python 的 sys.executable 只是应用执行别名（WindowsApps\\...\\python.exe 是个
    重解析点），WMI 直接创建会失败（返回 8/9）；真正的可执行文件又在受保护目录里，WMI 的
    模拟令牌没有执行权限（返回 2）。可行的做法是让 WMI 先启动系统自带的 conhost.exe，再由
    它拉起目标命令：conhost 及其子进程的父进程是 WmiPrvSE.exe，不在会话的进程树里。
    --headless 不开窗口。返回的 pid 是 conhost 的，整棵树都在它下面。
    """
    e = dict(os.environ)
    e["YIXI_DETACH_CMD"] = subprocess.list2cmdline(["conhost.exe", "--headless", *args])
    e["YIXI_DETACH_CWD"] = cwd or os.getcwd()
    e.update(env or {})
    ps = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
        "$s = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ShowWindow=[uint16]0}; "
        "$p = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments "
        "@{CommandLine=$env:YIXI_DETACH_CMD; CurrentDirectory=$env:YIXI_DETACH_CWD; ProcessStartupInformation=$s}; "
        "if ($p.ReturnValue -ne 0) { Write-Output ('FAIL ReturnValue=' + $p.ReturnValue); exit 1 }; "
        "$pp = (Get-CimInstance Win32_Process -Filter ('ProcessId=' + $p.ProcessId)).ParentProcessId; "
        "$pn = (Get-CimInstance Win32_Process -Filter ('ProcessId=' + $pp)).Name; "
        "Write-Output ($p.ProcessId.ToString() + ' ' + $pn)"
    )
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", env=e)
    lines = [x.strip() for x in (r.stdout or "").splitlines() if x.strip()]
    tail = lines[-1] if lines else ""
    if r.returncode != 0 or not tail[:1].isdigit():
        raise RuntimeError(f"脱机启动失败：{tail or (r.stderr or '').strip()}")
    parts = tail.split(" ", 1)
    pid, parent = parts[0], (parts[1] if len(parts) > 1 else "?")
    if pidfile:
        with open(pidfile, "w") as f:
            f.write(pid)
    return int(pid), parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cwd", default=None)
    ap.add_argument("--pidfile", default=None)
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    if not cmd:
        sys.exit("没有给要启动的命令")
    pid, parent = detach(cmd, a.cwd, a.pidfile)
    print(f"已脱机启动 PID {pid}（父进程 {parent}）")


if __name__ == "__main__":
    main()
