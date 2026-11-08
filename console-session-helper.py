"""Inspect only the hidden synthetic console created by test_launcher.py."""
import ctypes as c
from ctypes import wintypes as w
import json
from pathlib import Path
import subprocess
import sys

if sys.argv[1] == 'inherited':
    result = subprocess.run([sys.argv[2]], timeout=15)
    Path(sys.argv[3]).write_text(json.dumps({'exit_code': result.returncode}))
    sys.exit(result.returncode)

kernel = c.WinDLL('kernel32', use_last_error=True)
kernel.AttachConsole.argtypes = [w.DWORD]
kernel.AttachConsole.restype = w.BOOL
kernel.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
kernel.CreateFileW.restype = w.HANDLE
kernel.CloseHandle.argtypes = [w.HANDLE]

class Coord(c.Structure):
    _fields_ = [('X', w.SHORT), ('Y', w.SHORT)]

class Rect(c.Structure):
    _fields_ = [('Left', w.SHORT), ('Top', w.SHORT), ('Right', w.SHORT), ('Bottom', w.SHORT)]

class ScreenInfo(c.Structure):
    _fields_ = [('Size', Coord), ('Cursor', Coord), ('Attributes', w.WORD),
                ('Window', Rect), ('Maximum', Coord)]

class Key(c.Structure):
    _fields_ = [('Down', w.BOOL), ('Repeat', w.WORD), ('Virtual', w.WORD),
                ('Scan', w.WORD), ('Character', w.WCHAR), ('Control', w.DWORD)]

class Event(c.Union):
    _fields_ = [('Key', Key), ('Padding', w.BYTE * 16)]

class Input(c.Structure):
    _fields_ = [('Type', w.WORD), ('Event', Event)]

kernel.GetConsoleScreenBufferInfo.argtypes = [w.HANDLE, c.POINTER(ScreenInfo)]
kernel.GetConsoleScreenBufferInfo.restype = w.BOOL
kernel.ReadConsoleOutputCharacterW.argtypes = [w.HANDLE, w.LPWSTR, w.DWORD, Coord, c.POINTER(w.DWORD)]
kernel.ReadConsoleOutputCharacterW.restype = w.BOOL
kernel.WriteConsoleInputW.argtypes = [w.HANDLE, c.POINTER(Input), w.DWORD, c.POINTER(w.DWORD)]
kernel.WriteConsoleInputW.restype = w.BOOL

def check(ok):
    if not ok:
        raise c.WinError(c.get_last_error())

kernel.FreeConsole()
check(kernel.AttachConsole(int(sys.argv[1])))
try:
    action = sys.argv[2]
    handle = kernel.CreateFileW('CONOUT$' if action == 'read' else 'CONIN$',
                                0xC0000000, 3, None, 3, 0, None)
    check(handle != w.HANDLE(-1).value)
    try:
        count = w.DWORD()
        if action == 'read':
            info = ScreenInfo()
            check(kernel.GetConsoleScreenBufferInfo(handle, c.byref(info)))
            start = max(0, info.Cursor.Y - 100)
            length = info.Size.X * (info.Cursor.Y - start + 1)
            buffer = c.create_unicode_buffer(length + 1)
            check(kernel.ReadConsoleOutputCharacterW(handle, buffer, length, Coord(0, start), c.byref(count)))
            result = {'text': buffer[:count.value]}
        elif action == 'cancel':
            # Only attached to this test's private hidden console. Ignore the
            # event in the helper itself; the fixture processes receive Ctrl+C.
            check(kernel.SetConsoleCtrlHandler(None, True))
            check(kernel.GenerateConsoleCtrlEvent(0, 0))
            result = {'ctrl_c_sent': True}
        else:
            assert action == 'enter'
            records = (Input * 2)()
            for index, down in enumerate([True, False]):
                records[index].Type = 1
                records[index].Event.Key = Key(down, 1, 13, 28, '\r', 0)
            check(kernel.WriteConsoleInputW(handle, records, 2, c.byref(count)))
            result = {'input_events': count.value}
        Path(sys.argv[3]).write_text(json.dumps(result), encoding='utf-8')
    finally:
        kernel.CloseHandle(handle)
finally:
    kernel.FreeConsole()
