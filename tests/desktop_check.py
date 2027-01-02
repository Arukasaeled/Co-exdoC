"""Opt-in, interactive Windows test. Moves the mouse only between the two test windows.

Run python tests/desktop_check.py with the project root on PYTHONPATH.
Do not touch the mouse during the check.
"""
import ctypes
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import psutil
import win32api
import win32con as wc
import win32gui as gui
import win32process

from app_fixture import AppTest
from prism import controls as ui
from prism.scene import ACTION
from test_profiles import sample
import direct


def peer():
    """A separate normal Win32 window. Report real WM_LBUTTONUP deliveries."""
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    def received(hwnd, msg, wp, lp):
        gui.SetWindowText(hwnd, str(int(gui.GetWindowText(hwnd)) + 1))
        return 0
    cls = gui.WNDCLASS()
    cls.hInstance = win32api.GetModuleHandle(None)
    cls.lpszClassName = "CoExdocTestPeer"
    cls.hbrBackground = wc.COLOR_APPWORKSPACE + 1
    cls.hCursor = gui.LoadCursor(0, wc.IDC_ARROW)
    cls.lpfnWndProc = {wc.WM_LBUTTONUP: received, wc.WM_DESTROY: lambda *_: gui.PostQuitMessage(0) or 0}
    atom = gui.RegisterClass(cls)
    hwnd = gui.CreateWindowEx(0,atom,"0",wc.WS_POPUP,0,0,100,100,0,0,cls.hInstance,None)
    print(hwnd, flush=True)
    gui.PumpMessages()


@contextmanager
def other_window():
    proc = subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()), "--peer"],
                            stdout=subprocess.PIPE, text=True)
    try:
        hwnd = int(proc.stdout.readline())
        try:
            # A Windows venv can use a redirector process.
            family = {proc.pid, *(p.pid for p in psutil.Process(proc.pid).children(recursive=True))}
            assert win32process.GetWindowThreadProcessId(hwnd)[1] in family
            yield hwnd
        finally:
            if gui.IsWindow(hwnd):
                gui.PostMessage(hwnd, wc.WM_CLOSE, 0, 0)
        assert proc.wait(timeout=5) == 0
    finally:
        proc.stdout.close()
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)


def root_at(point):
    return gui.GetAncestor(gui.WindowFromPoint(point), wc.GA_ROOT)


def visible_windows(pids):
    result = []
    def inspect(hwnd, _):
        if gui.IsWindowVisible(hwnd) and win32process.GetWindowThreadProcessId(hwnd)[1] in pids:
            result.append(hwnd)
        return True
    gui.EnumWindows(inspect, None)
    return result


class Mouse:
    def __init__(self, wait):
        self.wait = wait
        self.origin = self.last = gui.GetCursorPos()

    def restore(self):
        if gui.GetCursorPos() == self.last:
            win32api.SetCursorPos(self.origin)

    def point(self, target, pt):
        if gui.GetCursorPos()!=self.last or any(win32api.GetAsyncKeyState(k)<0 for k in (1,2,16,17,18)):
            raise AssertionError("another input is active")
        if root_at(pt) != target:
            raise AssertionError(f"unexpected window under {pt}: {root_at(pt)} vs {target}")
        win32api.SetCursorPos(pt)
        self.last = pt
        self.wait(65)
        if gui.GetCursorPos() != pt or root_at(pt) != target:
            raise AssertionError("test window or pointer moved")

    def click(self, target, pt, delta=None):
        self.point(target, pt)
        if any(win32api.GetAsyncKeyState(k) < 0 for k in (1, 2, 16, 17, 18)):
            raise AssertionError("another input is active")
        win32api.mouse_event(wc.MOUSEEVENTF_LEFTDOWN, 0, 0)
        try:
            self.wait(65)
            if gui.GetCursorPos()!=pt:
                raise AssertionError("desktop pointer moved while pressed")
            if delta:
                self.last = pt[0] + delta[0], pt[1] + delta[1]
                win32api.SetCursorPos(self.last)
                self.wait(160)
                if gui.GetCursorPos()!=self.last:
                    raise AssertionError("drag was interrupted or reached desktop boundary")
        finally:
            win32api.mouse_event(wc.MOUSEEVENTF_LEFTUP, 0, 0)
        self.wait(155)


def cross_process(owner, scale, wait, mouse):
    """After initial positioning, alternate the foreground using mouse input alone."""
    px = lambda value: round(value * scale)
    x, y, r, b = gui.GetWindowRect(owner)
    def pos(u,v):
        return round(x+(r-x)*u),round(y+(b-y)*v)
    pid = win32process.GetWindowThreadProcessId(owner)[1]
    assert not gui.GetWindowLong(owner, wc.GWL_EXSTYLE) & wc.WS_EX_TOPMOST
    # Activate the shell through paint outside the native panel. Otherwise
    # the launcher's foreground window can cover the later exposed strip.
    if gui.GetForegroundWindow() != owner:
        rim = [pos(u,v) for u,v in ((.94,.46),(.92,.5),(.9,.27),(.28,.174))]
        landing = next((pt for pt in rim if root_at(pt)==owner),None)
        assert landing is not None, "The shell's painted rim is obscured by another application"
        mouse.click(owner, landing)
        assert gui.GetForegroundWindow()==owner
    with other_window() as other:
        peer_pid = win32process.GetWindowThreadProcessId(other)[1]
        assert pid != peer_pid
        print(f"app pid={pid} hwnd={owner}, peer pid={peer_pid} hwnd={other}, rect={(x,y,r,b)}")
        solid = [pos(.28,.174),pos(.225,.49),pos(.52,.47),pos(.8,.45),pos(.50,.863)]
        gaps = [pos(.5,.146),pos(.825,.777),pos(.5,.986),pos(.5,.016)]
        # Show the peer at the head of the normal desktop stack. Physical
        # clicks then perform every activation and reordering under test.
        gui.SetWindowPos(other, wc.HWND_TOP, x+px(105), y, r-x, b-y, wc.SWP_SHOWWINDOW|wc.SWP_NOACTIVATE)
        wait(150)
        # A different app can keep the foreground until the first click.
        # Start on a visible part of the peer, preferably outside the shell.
        landing=next((pt for pt in [(r+px(48),(y+b)//2),*reversed(solid)] if root_at(pt)==other),None)
        assert landing is not None, "The disposable peer is obscured by another application"
        mouse.click(other, landing)
        assert gui.GetForegroundWindow() == other
        assert not gui.GetWindowLong(other, wc.GWL_EXSTYLE) & wc.WS_EX_TOPMOST
        hits = int(gui.GetWindowText(other))
        assert hits == 1
        for left in (True, False):
            if not left:
                gui.SetWindowPos(other, 0, x-px(105), y, r-x, b-y, wc.SWP_NOACTIVATE | wc.SWP_NOZORDER)
                wait(140)
            exposed = (x+px(68) if left else r-px(68), (y+b)//2)
            edge = r-3 if left else x+3
            clear = [(edge, y+3), (edge, b-3)]
            if left:
                clear.extend(gaps)
            for pt in clear:
                roots = [root_at(p) for p in solid]
                assert roots == [other]*len(solid), (roots, other, gui.GetForegroundWindow())
                mouse.click(owner, exposed)
                assert gui.GetForegroundWindow() == owner
                assert [root_at(p) for p in solid] == [owner]*len(solid)
                assert [root_at(p) for p in clear] == [other]*len(clear)
                mouse.click(other, pt)
                hits += 1
                assert gui.GetForegroundWindow() == other
                assert int(gui.GetWindowText(other)) == hits
                assert [root_at(p) for p in solid] == [other]*len(solid)
                print(f"through {pt}: foreground {owner} -> {other}, shell/dial/gate/models/key together, through clicks={hits-1}")
        mouse.click(owner, exposed)
    wait(120)
    assert gui.GetWindowRect(owner)==(x,y,r,b),("unexpected move",gui.GetWindowRect(owner))
    assert gui.GetForegroundWindow() == owner


class Desktop(AppTest):
    def runTest(self):
        self.source.set_result((None, {"alpha": {}, "beta": {}}))
        ids = [direct.save_profile(sample(n)) for n in ("A", "B", "C")]
        self.g["refresh"]()
        self.spin(400)
        s = self.g["shell"]
        box = self.g["workspace"]
        mouse = Mouse(self.spin)
        self.addCleanup(mouse.restore)
        self.assertEqual(visible_windows({os.getpid()}), [s.owner])
        initial=gui.GetWindowRect(s.owner)
        with patch.dict(self.g, {"open_one": self.fail}):
            cross_process(s.owner, ui.SCALE, self.spin, mouse)
            name = box.fields["name"]
            mouse.click(s.owner, (name.winfo_rootx()+ui.px(18), name.winfo_rooty()+ui.px(14)))
            self.assertEqual(self.w.focus_get(), name)
            board = box.board
            mouse.click(s.owner, (board.winfo_rootx()+round(.296*board.winfo_width()),
                                  board.winfo_rooty()+round(.88*board.winfo_height())))
            self.assertEqual(self.w.focus_get(), self.w)
            self.w.event_generate("<Right>")
            self.spin(300)
            self.assertEqual(self.g["current_id"], ids[1])
            with patch.dict(self.g, {"open_one": lambda c: self.assertEqual(c.id, ids[1])}):
                self.w.event_generate("<Return>")
                self.assertGreater(s.scene.fired, 0)
            x, y, r, b = gui.GetWindowRect(s.owner)
            self.assertEqual((x,y,r,b),initial)
            _,cx,cy,*_ = next(row for row in s.scene.hits if row[0] == ids[2])
            mouse.click(s.owner,(x+ui.px(cx),y+ui.px(cy)))
            self.assertEqual(self.g["current_id"], ids[2])
            dial = (x+ui.px(s.scene.dial[0]),y+ui.px(s.scene.dial[1]))
            mouse.point(s.owner,dial)
            win32api.mouse_event(wc.MOUSEEVENTF_WHEEL, 0, 0, 120)
            self.spin(360)
            self.assertEqual(self.g["current_id"], ids[1])
            _,cx,cy,*_ = next(row for row in s.scene.hits if row[0] is ACTION)
            with patch.dict(self.g,{"open_one":lambda c:self.assertEqual(c.id,ids[1])}):
                fired=s.scene.fired
                mouse.click(s.owner,(x+ui.px(cx),y+ui.px(cy)))
                self.assertGreater(s.scene.fired,fired)
            print("native entry, board focus, Right/Return (mock), dial click, wheel and command key passed")
            mouse.click(s.owner, (x+round((r-x)*.28),y+round((b-y)*.17)), (24, 18))
            moved = gui.GetWindowRect(s.owner)
            self.assertEqual(moved, (x+24, y+18, r+24, b+18))
            x, y, r, b = moved
            mouse.click(s.owner,(x+round((r-x)*.916),y+round((b-y)*.634)), (42, 36))
            self.spin(190)
            self.assertEqual(gui.GetWindowRect(s.owner), (x, y, r+42, b+36))
            self.assertEqual(s.size[0], (r+42-x, b+36-y))
            self.assertIsNone(s.drag)
            key = self.g["shoulder"].tools["min"]
            mouse.click(s.owner, (key.winfo_rootx()+ui.px(15), key.winfo_rooty()+ui.px(15)))
            self.spin(260)
            self.assertTrue(gui.IsIconic(s.owner))
            gui.PostMessage(s.owner, wc.WM_SYSCOMMAND, wc.SC_RESTORE, 0)
            self.spin(350)
            self.assertFalse(gui.IsIconic(s.owner))
            self.assertEqual(visible_windows({os.getpid()}), [s.owner])
            self.assertEqual(root_at((x+round((r+42-x)*.28),y+round((b+36-y)*.17))),s.owner)
            self.assertEqual(root_at(((x+r+42)//2,y+round((b+36-y)*.863))),s.owner)
            print("drag +24/+18, resize +42/+36, minimize/restore passed")


if __name__ == "__main__":
    if "--peer" in sys.argv:
        peer()
    else:
        unittest.main()
