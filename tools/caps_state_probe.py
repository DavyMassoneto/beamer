"""On a real Windows desktop, the two Windows halves of the Caps Lock change against the real OS:
the keyboard hook, ToUnicodeEx, GetKeyState, VkKeyScanW and SendInput, with nothing stood in for but
the link between the two halves and the last step, the letter reaching an app.

Sender: capture_win.Hooks installed for real. K, Caps Lock, K, Caps Lock, K are pressed with
keybd_event, which the hook reads as the hand's, while a stand-in for LinkSender swallows every key
and reports each Caps Lock press, as it does while the input is on a peer with `caps_case`.
Receiver: what input_injector plans for each name the sender produced, reading this PC's real Caps
Lock, which is turned over for real where the sender's press would have arrived.

Run from a checkout of the branch: python caps_state_probe.py <checkout>
"""
import ctypes
import subprocess
import sys
import time

ROOT = sys.argv[1]
sys.path[:0] = [ROOT + "/win_app", ROOT]
import capture_win  # noqa: E402
import input_injector  # noqa: E402

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_ulong, ctypes.c_size_t]
K, CAPS = (0x4B, 0x25), (0x14, 0x3A)
failures = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f": {detail}"), flush=True)
    if not ok:
        failures.append(name)


def real_lock():
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", "[Console]::CapsLock"],
                         capture_output=True, text=True).stdout.strip()
    return out == "True"


def hand(key):
    """A key from the keyboard: no Beamer mark, so the hook takes it as the hand's."""
    for flags in (0, 2):
        user32.keybd_event(key[0], key[1], flags, 0)
        time.sleep(0.06)
    time.sleep(0.12)


def set_real_lock(on):
    if real_lock() != on:
        hand(CAPS)
        time.sleep(0.3)
    return real_lock() == on


class Peer:
    """LinkSender as the hook sees it while the input is away: every key is the peer's."""

    def __init__(self):
        self.names, self.hooks, self.swallow = [], None, True

    def on_key(self, name, down, vk, us):
        if not self.swallow:
            return False
        if down:
            self.names.append(name)
            if name == "caps_lock":
                self.hooks.caps_lock_sent()
        return True


def sender(lock, following):
    """The names the real hook gives K, Caps Lock, K, Caps Lock, K with this PC's lock at `lock`."""
    peer = Peer()
    hooks = capture_win.Hooks(peer.on_key, lambda *a: False, lambda *a: None)
    peer.hooks = hooks
    peer.swallow = False
    hooks.start()
    try:
        if not set_real_lock(lock):
            return None, None
        time.sleep(0.2)
        hooks._state.caps_lock = capture_win.read_caps_lock()
        peer.swallow = True
        hooks.follow_caps_lock(following)
        for key in (K, CAPS, K, CAPS, K):
            hand(key)
        time.sleep(0.3)
        hooks.follow_caps_lock(False)
        return [name for name in peer.names if name != "caps_lock"], real_lock()
    finally:
        peer.swallow = False
        hooks.stop()


def receiver(names, lock, cased):
    """What this PC types for the names, a Caps Lock press arriving between each, from the real
    plan: a Unicode packet types its own character, a plain key what this PC's lock makes of it."""
    if not set_real_lock(lock):
        return None
    typed, plans = [], []
    send = input_injector._send_input
    input_injector._send_input = lambda *inputs: plans.append([(i.union.ki.wVk, i.union.ki.wScan, i.union.ki.dwFlags) for i in inputs])
    try:
        for index, name in enumerate(names):
            if index:
                input_injector._send_input = send
                input_injector.inject_key("caps_lock", True)  # the sender's press, played for real
                input_injector.inject_key("caps_lock", False)
                input_injector._send_input = lambda *inputs: plans.append([(i.union.ki.wVk, i.union.ki.wScan, i.union.ki.dwFlags) for i in inputs])
                time.sleep(0.25)
            now = real_lock()
            del plans[:]
            (input_injector.inject_cased_key if cased else input_injector.inject_key)(name, True, "k")
            vk, scan, flags = plans[0][0]
            (input_injector.inject_cased_key if cased else input_injector.inject_key)(name, False, "k")
            typed.append(chr(scan) if flags & input_injector.KEYEVENTF_UNICODE else (chr(vk) if now else chr(vk).lower()))
    finally:
        input_injector._send_input = send
        input_injector.release_all()
    return "".join(typed)


found = real_lock()
print("layout:", hex(user32.GetKeyboardLayout(0) & 0xFFFF), "| Caps Lock found:", found, flush=True)
try:
    for sender_lock in (False, True):
        names, after = sender(sender_lock, True)
        expected = ["K", "k", "K"] if sender_lock else ["k", "K", "k"]
        check(f"sender, lock {sender_lock}, following: the hook names K, Caps Lock, K, Caps Lock, K as {expected}", names == expected, names)
        check(f"sender, lock {sender_lock}: its own lock did not move for the presses it sent on", after == sender_lock, after)
        for receiver_lock in (False, True):
            typed = receiver(expected, receiver_lock, True)
            check(f"receiver, lock {receiver_lock}: types {''.join(expected)} as sent, whatever its own lock", typed == "".join(expected), typed)
            check(f"receiver, lock {receiver_lock}: two presses leave its lock as it was", real_lock() == receiver_lock, real_lock())
        plain, _ = sender(sender_lock, False)
        old = ["K", "K", "K"] if sender_lock else ["k", "k", "k"]
        check(f"sender, lock {sender_lock}, to a peer without caps_case: names stay {old}, as in 1.5.21", plain == old, plain)
    # A peer without the capability: a plain key takes this PC's lock, as 1.5.21 types it.
    check("receiver without caps_case, lock off, sent kkk: types kKk", receiver(["k", "k", "k"], False, False) == "kKk")
    check("receiver without caps_case, lock on, sent kkk: types KkK", receiver(["k", "k", "k"], True, False) == "KkK")
finally:
    set_real_lock(found)
    print("Caps Lock left:", real_lock(), flush=True)
print(f"{len(failures)} failed" if failures else "all passed", flush=True)
sys.exit(min(len(failures), 100))
