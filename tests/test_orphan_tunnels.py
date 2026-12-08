"""HM_start reaps tunnels left by an engine that died without its clean shutdown (2026-12-09)."""
from types import SimpleNamespace

import psutil
import pytest

import HM_start

CF = [r"C:\Program Files (x86)\cloudflared\cloudflared.EXE", "tunnel", "--url", "http://127.0.0.1:8501"]
SSH = ["ssh", "-i", "k", "-R", "hm2026:80:127.0.0.1:8501", "serveo.net"]


class _Proc:
    def __init__(self, pid, ppid, cmdline, created, killed):
        self.info = {"pid": pid, "ppid": ppid, "cmdline": cmdline, "create_time": created}
        self._killed = killed

    def kill(self):
        self._killed.append(self.info["pid"])


def test_only_tunnels_whose_engine_is_gone_are_closed(monkeypatch):
    killed = []
    procs = [_Proc(1, 100, CF, 50.0, killed),                 # engine 100 is gone
             _Proc(2, 200, CF, 50.0, killed),                 # engine 200 still running: keep
             _Proc(3, 300, SSH, 50.0, killed),                # PID 300 reused by a newer process
             _Proc(4, 100, ["python", "HM_start.py"], 50.0, killed),   # not a tunnel
             _Proc(5, 100, CF[:-1] + ["http://127.0.0.1:9999"], 50.0, killed)]  # another port
    parents = {200: 10.0, 300: 90.0}

    def fake_process(pid):
        if pid not in parents:
            raise psutil.NoSuchProcess(pid)
        return SimpleNamespace(create_time=lambda: parents[pid])
    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: iter(procs))
    monkeypatch.setattr(psutil, "Process", fake_process)
    assert HM_start._reap_orphan_tunnels(8501) == [1, 3]
    assert killed == [1, 3]


@pytest.mark.parametrize("cmd,ours", [(CF, True), (SSH, True), (["ssh", "127.0.0.1:8501", "github.com"], False), (None, False)])
def test_tunnel_match(cmd, ours):
    assert HM_start._is_our_tunnel(cmd, 8501) is ours
