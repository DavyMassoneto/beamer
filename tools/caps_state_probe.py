"""On a real Windows desktop: what the injector reads as this PC's Caps Lock right after it has
injected a Caps Lock press itself.

inject_cased_key decides how to type a letter from caps_lock_on(), which is GetKeyState(VK_CAPITAL).
GetKeyState answers from the calling thread's own input state, which Windows brings up to date only
as that thread takes messages off its queue. Beamer's injecting thread is a link's thread, which has
no message queue of its own.

Hypothesis: on such a thread GetKeyState does not follow a Caps Lock press the thread itself has
just injected, so a letter that comes straight after is typed for the lock as it was. Confirmed if
the first column below stays as it was after the press while the lock really did turn over.

Prints, after each injected press: GetKeyState on the injecting thread, GetAsyncKeyState's toggle
bit there, and the lock as a fresh process reads it. The lock is left as it was found.
"""
import ctypes
import subprocess
import sys
import threading
import time

sys.path[:0] = ["win_app", "."]
import input_injector  # noqa: E402

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetKeyState.restype = ctypes.c_short
user32.GetAsyncKeyState.restype = ctypes.c_short
VK_CAPITAL = 0x14


def fresh_process():
    """The lock as a process started now sees it: the real state, whatever any thread remembers."""
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", "[Console]::CapsLock"],
                         capture_output=True, text=True).stdout.strip()
    return out == "True"


def here():
    return bool(user32.GetKeyState(VK_CAPITAL) & 1), bool(user32.GetAsyncKeyState(VK_CAPITAL) & 1)


def press():
    input_injector.inject_key("caps_lock", True)
    input_injector.inject_key("caps_lock", False)


rows = []


def on_a_link_thread():
    """As the receiver does it: one thread, no window, no message loop, injecting as input arrives."""
    rows.append(("start", *here(), fresh_process()))
    for delay in (0.0, 0.05, 0.4):
        press()
        at_once = here()
        time.sleep(delay)
        rows.append((f"press, read at once / after {delay:.2f} s", at_once[0], here()[0], fresh_process()))


found = fresh_process()
print("lock found:", found, flush=True)
thread = threading.Thread(target=on_a_link_thread, name="Beamer-v6-link")
thread.start()
thread.join()
for row in rows:
    print(row, flush=True)
if fresh_process() != found:
    press()
    time.sleep(0.3)
print("lock left:", fresh_process(), flush=True)
real = [row[-1] for row in rows]
seen = [row[1] for row in rows]
print("the injecting thread's GetKeyState followed its own presses at once:", seen == real, "| real:", real, "| seen:", seen)
