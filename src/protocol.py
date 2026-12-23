"""Rainy Studio protocol v1. A stock device sees a VIA brightness query."""

import secrets
import struct
import time
import zlib

import hid

USB = 0x5055
DONGLE = 0x5088
PORTS = {USB: ("Rainy 75", "USB"), DONGLE: ("Wireless Gaming Keyboard", "2,4 ГГц")}
# Reply timeouts per attempt. The receiver adds radio latency and the keyboard
# may need a moment to wake up, so it gets more time and more attempts.
TIMEOUTS = {USB: 0.35, DONGLE: 1.2}
# How often firmware v4 advances a glide (LED draws per second, measured).
DRAWS_PER_SECOND = 83
PREFIX = b"\x08\x03\x01\0\0R751"
TAG = b"R751"
SIZE = 243
COMMIT = 14
DISABLE = 15
# Effect used as a carrier when the keyboard reports "off": the firmware only
# draws custom colors while a stock effect and a non-zero brightness are set.
CARRIER_MODE = 1
CARRIER_LEVEL = 9


class Device:
    """hid.device in non-blocking mode. hidapi keeps Python's GIL while it
    blocks in a read, which froze the whole window for as long as the 2.4 GHz
    receiver took to answer. Here waiting is short sleeps, which let the UI run."""

    def __init__(self):
        self.raw = hid.device()

    def open_path(self, path):
        self.raw.open_path(path)
        try:
            self.raw.set_nonblocking(1)
        except OSError:
            self.raw.close()
            raise

    def write(self, data):
        return self.raw.write(data)

    def read(self, size, timeout_ms=0):
        deadline = time.monotonic() + timeout_ms / 1000
        while True:
            data = self.raw.read(size)
            if data or time.monotonic() >= deadline:
                return data
            time.sleep(0.0007)

    def close(self):
        self.raw.close()


class LinkError(Exception):
    pass


class WriteFailed(LinkError):
    """Device is online, but could not persist the configuration."""


class Rejected(LinkError):
    """The firmware answered 0xEE: the staged frame is incomplete or stale."""


class Taken(LinkError):
    """A mix key was pressed (firmware V9): the keyboard shows its own mix now."""


class DisplayWarning(Exception):
    """The device accepted the profile but could not confirm visible output."""

    def __init__(self, label, message):
        super().__init__(message)
        self.label = label


def request(op, token, body=b""):
    if len(token) != 2 or len(body) > 20:
        raise ValueError("Bad packet size")
    return (PREFIX + bytes([op]) + token + body).ljust(32, b"\0")


def transaction(frame, token, glide=0, hold=0):
    if len(frame) != SIZE:
        raise ValueError("Expected 81 RGB triplets")
    for offset in range(0, SIZE, 20):
        yield request(1 + offset // 20, token, frame[offset : offset + 20])
    yield commit_packet(frame, token, glide, hold)


def commit_packet(frame, token, glide=0, hold=0):
    """Bytes 16-17 ask firmware v3+ to glide into the frame (0 = at once):
    v4 moves in a straight line over `glide` draws, v3 eases by glide/16.
    Byte 18, firmware v7: seconds without a new frame after which a mix stored
    in the keyboard takes over (0 = never)."""
    tail = zlib.crc32(frame).to_bytes(4, "little") + glide.to_bytes(2, "little")
    return request(COMMIT, token, tail + (bytes([hold]) if hold else b""))


def battery(device, timeout=0.45):
    packet = request(30, secrets.token_bytes(2))
    drain(device)
    if device.write(bytes(1) + packet) != 33:
        return None
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        reply = bytes(device.read(32, max(1, int(1000 * (deadline-time.monotonic())))))
        if not reply:
            break
        if (len(reply) == 32 and reply[:3] == packet[:3] and reply[5:12] == packet[5:12]
                and reply[3] == 0xa7 and reply[4] in (16,17) and reply[15] == 0xb6
                and reply[12] <= 100 and max(reply[13:15]) <= 1):
            return tuple(reply[12:15])
    return None


def version(device, timeout=0.45):
    """Extension version: 0 for images before v3 (they reject op 29). Silence is
    no answer: a keyboard taken for an old one would stay so until it is unplugged."""
    drain(device)
    for _ in range(3):
        packet = request(29, secrets.token_bytes(2))
        if device.write(b"\0" + packet) != 33:
            raise LinkError("Не удалось передать запрос")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            reply = bytes(device.read(32, max(1, int(1000 * (deadline - time.monotonic())))))
            if not reply:
                break
            if len(reply) == 32 and reply[:3] == packet[:3] and reply[5:12] == packet[5:12] and reply[3] == 0xA7:
                return reply[12] if reply[4] in (0x10, 0x11) else 0
    raise LinkError("Нет ответа. Разбуди клавиатуру и повтори попытку.")


def exchange(device, packet, attempts=3, timeout=0.45, first=0.2):
    """Every tagged packet can be repeated safely. Over the 2.4 GHz receiver an
    answer takes 20 ms, 65 at worst, and one in some 300 gets lost: the first
    wait is short, or each loss would freeze the animation for the timeout."""
    waits = [timeout] * attempts
    if attempts > 1 and first < timeout:
        waits.insert(0, first)
    for wait in waits:
        if device.write(b"\0" + packet) != 33:
            raise LinkError("Не удалось передать запрос")
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            reply = bytes(device.read(32, max(1, int(1000 * (deadline - time.monotonic())))))
            if not reply:
                break
            # Late answers to earlier attempts or other packets are skipped.
            if reply[:3] != packet[:3] or reply[5:] != packet[5:]:
                continue
            if reply[3] != 0xA7:
                return None
            if reply[4] == 0xed:
                raise WriteFailed("Ошибка записи")
            if reply[4] not in (0x10, 0x11):
                raise Rejected("Клавиатура отклонила профиль. Повтори отправку.")
            return reply[4] == 0x11
    raise LinkError("Нет ответа. Разбуди клавиатуру и повтори попытку.")


def transfer(device, frame, timeout=0.45):
    token = secrets.token_bytes(2)
    if frame is None:
        if exchange(device, request(DISABLE, token), timeout=timeout) is not False:
            raise LinkError("Нет подтверждения возврата к эффектам")
        return
    for attempt in range(2):
        try:
            for packet in transaction(frame, token):
                active = exchange(device, packet, timeout=timeout)
                if active is None:
                    raise LinkError("Требуется прошивка Rainy Studio")
                if packet[9] == COMMIT and not active:
                    raise LinkError("Нет подтверждения применения профиля")
            return
        except Rejected:
            # A block was lost on the way. Restart the whole frame once.
            if attempt:
                raise
            token = secrets.token_bytes(2)


# -- the layer mix inside the keyboard (firmware V7, op 62 and up V8, 64 and up V9) --
MIX_STATUS, MIX_BLOCK, MIX_COMMIT, MIX_OFF, MIX_PLAY, MIX_INPUT = 31, 32, 60, 61, 62, 63
MIX_SLOT, MIX_CHOOSE, MIX_READ, MIX_IDLE = 64, 65, 66, 67


SLOTS, NOBODY = 5, 255  # stored mixes of firmware V9, "none of them"


def ask(device, op, body=b"", timeout=0.45, need="V8"):
    """A question whose answer comes in the body. Raises Rejected when the keyboard refuses."""
    for _ in range(3):
        packet = request(op, secrets.token_bytes(2), body)
        if device.write(b"\0" + packet) != 33:
            raise LinkError("Не удалось передать запрос")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            reply = bytes(device.read(32, max(1, int(1000 * (deadline - time.monotonic())))))
            if not reply:
                break
            if len(reply) == 32 and reply[:3] == packet[:3] and reply[5:12] == packet[5:12]:
                if reply[3:5] == b"\xa7\xed":
                    raise WriteFailed("Ошибка записи")
                if reply[3] != 0xA7 or reply[4] not in (0x10, 0x11):
                    raise Rejected("Нужна прошивка " + need)
                return reply
    raise LinkError("Нет ответа. Разбуди клавиатуру и повтори попытку.")


def mix_status(device, timeout=0.45):
    """What the keyboard keeps and shows. Raises Rejected before V7."""
    reply = ask(device, MIX_STATUS, timeout=timeout)
    bits, new = reply[12], reply[20] >= 9
    return {
        "enabled": bool(bits & 1), "shown": bool(bits & 2), "saved": bool(bits & 8),
        "proved": bool(bits & 16), "live": bool(bits & 32), "error": reply[13], "mode": reply[14], "fps": reply[15],
        "crc": int.from_bytes(reply[16:20], "little"),
        # V8, for tuning. Of the last second: turns of the main loop,
        # milliseconds spent on the mix, the longest turn in us.
        "load": struct.unpack("<3H", reply[21:27]),
        # V9: the chosen slot, minutes until the light goes out, a key overruled the program.
        "slot": reply[27] if new else 0, "idle": reply[28] if new else None, "taken": new and bool(reply[29] & 1),
        "minor": reply[30] if new else 0,  # V9.2 says 2, the ones before 0
    }


def slot_state(device, n, timeout=0.45):
    reply = ask(device, MIX_SLOT, bytes([n]), timeout, "V9")
    return {"filled": bool(reply[13] & 1), "proved": bool(reply[13] & 2), "chosen": bool(reply[13] & 4),
            "length": int.from_bytes(reply[14:16], "little"), "crc": int.from_bytes(reply[16:20], "little")}


def slot_read(device, n, length, crc, timeout=0.45):
    """The mix as it was stored. None when it does not match its checksum."""
    if not 0 <= n < SLOTS or length not in (52, 100, 148, 196, 244, 292, 535):
        return None
    blob = b"".join(ask(device, MIX_READ, bytes([n, i]), timeout, "V9")[12:32] for i in range((length + 19) // 20))[:length]
    return blob if zlib.crc32(blob) == crc else None


def upload(device, blob, timeout=0.45, slot=0):
    """Sends a packed mix. The keyboard starts it and writes it to its flash."""
    if not 0 <= slot < SLOTS or not 1 <= len(blob) <= 535:
        raise ValueError("Invalid mix or slot")
    token = secrets.token_bytes(2)
    for i in range(0, len(blob), 20):
        exchange(device, request(MIX_BLOCK + i // 20, token, blob[i : i + 20]), timeout=timeout)
    tail = zlib.crc32(blob).to_bytes(4, "little") + len(blob).to_bytes(2, "little")
    tail += bytes([slot]) if slot else b""
    # Erasing the flash sector holds the answer back for a moment.
    exchange(device, request(MIX_COMMIT, token, tail), timeout=max(timeout, 1.5), first=1.5)
    state = mix_status(device, timeout)
    if not state["enabled"] or state["crc"] != zlib.crc32(blob) or state["slot"] != slot:
        raise LinkError("Клавиатура не приняла микс. Повтори.")
    return state


def mix_off(device, timeout=0.45):
    exchange(device, request(MIX_OFF, secrets.token_bytes(2)), timeout=timeout)


class Stage:
    """An effect the keyboard draws itself while the program steers it
    (firmware V8). It lives in RAM: nothing wears the flash, and the mix stored
    there returns afterwards. Over the 2.4 GHz receiver a streamed frame costs
    14 round trips of 20 ms. Here only changes travel: the settings when they
    change, one packet of levels for sound and load, a sign of life otherwise."""

    HOLD = 8  # seconds the effect plays on without a word from the program
    TOUCH = 2.0  # say something at least this often
    LOST = 6  # unanswered packets of levels in a row until the link is down
    TURN = 30  # turns of 600 us instead of 400, in units of 20: 28 frames a
    MANY = 4  # second instead of 19 with six heavy layers. For more than MANY.

    def __init__(self):
        self.reset()

    def reset(self):
        self.blob = self.token = None
        self.dim = 100
        self.at = 0.0
        self.lost = 0

    def commit(self, device, blob, dim, timeout):
        tail = zlib.crc32(blob).to_bytes(4, "little") + len(blob).to_bytes(2, "little")
        # The last byte: a new start, also over a mix chosen with a key (V9).
        tail += bytes([self.HOLD, dim, self.TURN if blob[1] > self.MANY else 0, self.blob is None])
        if exchange(device, request(MIX_PLAY, self.token, tail), timeout=timeout) is None:
            raise LinkError("Требуется прошивка Rainy Studio")
        self.blob, self.dim, self.at = blob, dim, time.monotonic()

    def upload(self, device, blob, dim, timeout):
        old = self.blob
        if old is None or len(old) != len(blob):
            self.token, old = secrets.token_bytes(2), None
        for i in range(0, len(blob), 20):
            block = blob[i : i + 20]
            if old is None or old[i : i + 20] != block:
                exchange(device, request(MIX_BLOCK + i // 20, self.token, block), timeout=timeout)
        self.commit(device, blob, dim, timeout)

    def play(self, device, blob, levels=None, dim=100, timeout=0.45):
        for again in (True, False):
            try:
                if blob != self.blob:
                    self.upload(device, blob, dim, timeout)
                elif dim != self.dim or (levels is None and time.monotonic() - self.at >= self.TOUCH):
                    self.commit(device, blob, dim, timeout)
                if levels is not None:
                    self.feed(device, levels)
                return
            except Rejected:
                # It slept and forgot, or shows something else: once more in full.
                self.reset()
                if mix_status(device, timeout)["taken"]:
                    raise Taken("Микс выбран на клавиатуре") from None
                if not again:
                    raise
            except (LinkError, OSError):
                self.reset()
                raise

    def feed(self, device, levels):
        """Levels grow old at once, so a lost packet is not repeated."""
        try:
            exchange(device, request(MIX_INPUT, self.token, levels), 1, 0.12)
        except Rejected:
            raise
        except LinkError:
            self.lost += 1
            if self.lost >= self.LOST:
                raise
        else:
            self.lost = 0
            self.at = time.monotonic()


class Streamer:
    """Animation frames with as few packets as possible.

    The firmware keeps the staged image between commits and only checks
    that every block arrived in the current session and the CRC matches. So
    after one full frame the same session takes just the blocks that changed,
    then a commit. Block 1 opens a session (it clears the received mask), so
    it is only resent with a full frame. Over the 2.4 GHz receiver every
    packet costs one round trip (8-20 ms), so each frame sends at most
    `budget` blocks: the ones furthest from what the keyboard shows, with
    blocks that waited longer getting a boost so none of them starves."""

    BLOCKS = (SIZE + 19) // 20
    version = 0  # firmware v3+ keeps block 1 within a session and can glide
    TOLERANCE = 3  # per channel, invisible on the LEDs
    FIRST_LIMIT = 40  # block 1 drift that forces a full frame
    FULL_EVERY = 90  # frames between full refreshes, a safety net
    HOLD = 5  # seconds, see commit_packet
    ALIVE = 1.5  # resend an unchanged frame this often

    def __init__(self):
        self.reset()

    def reset(self):
        self.last_commit = 0.0
        self.interval = 0.0
        self.token = None
        self.shown = None
        self.age = [0] * self.BLOCKS
        self.since_full = 0

    @property
    def hold(self):
        return self.HOLD if self.version >= 7 else 0

    @staticmethod
    def block(frame, i):
        return frame[i * 20 : min(SIZE, i * 20 + 20)]

    def error(self, frame, i):
        a, b = self.block(frame, i), self.block(self.shown, i)
        return max(abs(x - y) for x, y in zip(a, b))

    def full(self, device, frame, timeout, glide=0):
        self.token = secrets.token_bytes(2)
        self.shown = None
        for packet in transaction(frame, self.token, glide, self.hold):
            active = exchange(device, packet, timeout=timeout)
            if active is None:
                raise LinkError("Требуется прошивка Rainy Studio")
            if packet[9] == COMMIT and not active:
                raise LinkError("Нет подтверждения применения профиля")
        self.shown = bytes(frame)
        self.age = [0] * self.BLOCKS
        self.since_full = 0
        return self.BLOCKS + 1

    def send(self, device, frame, timeout, budget, glide=0):
        """Returns how many packets went out (0 when nothing changed)."""
        try:
            if self.shown is None or self.since_full >= self.FULL_EVERY:
                return self.full(device, frame, timeout, glide)
            errors = [self.error(frame, i) for i in range(self.BLOCKS)]
            first = 0 if self.version >= 3 else 1
            if first and errors[0] > self.FIRST_LIMIT:
                return self.full(device, frame, timeout, glide)
            waiting = [i for i in range(first, self.BLOCKS) if errors[i] > self.TOLERANCE]
            if not waiting:
                if not self.hold or time.monotonic() - self.last_commit < self.ALIVE:
                    return 0
                # A still picture: tell the keyboard that the program is here.
                exchange(device, commit_packet(self.shown, self.token, glide, self.hold), timeout=timeout)
                return 1
            waiting.sort(key=lambda i: errors[i] * (1 + 0.5 * self.age[i]), reverse=True)
            chosen = set(waiting[:budget])
            shown = bytearray(self.shown)
            for i in sorted(chosen):
                data = self.block(frame, i)
                exchange(device, request(1 + i, self.token, data), timeout=timeout)
                shown[i * 20 : i * 20 + len(data)] = data
            commit = commit_packet(bytes(shown), self.token, glide, self.hold)
            if not exchange(device, commit, timeout=timeout):
                raise LinkError("Нет подтверждения применения профиля")
            self.shown = bytes(shown)
            self.since_full += 1
            for i in range(self.BLOCKS):
                self.age[i] = 0 if i in chosen else self.age[i] + (i in waiting)
            return len(chosen) + 1
        except (Rejected, LinkError, OSError):
            self.reset()
            raise


def status(device, timeout=0.45):
    """Hardware brightness, effect and the render counter from the extension."""
    for _ in range(3):
        packet = request(28, secrets.token_bytes(2))
        if device.write(b"\0" + packet) != 33:
            raise LinkError("Не удалось передать запрос")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            reply = bytes(device.read(32, max(1, int(1000 * (deadline - time.monotonic())))))
            if not reply:
                break
            if len(reply) == 32 and reply[:3] == packet[:3] and reply[5:12] == packet[5:12]:
                if reply[3:5] not in (b"\xa7\x10", b"\xa7\x11"):
                    raise LinkError("Нет ответа о выводе")
                return reply[17], reply[18], reply[15:17]
    raise LinkError("Нет ответа о выводе")


def snapshot(device, timeout=0.45):
    """The 243 bytes the LED encoder is sending right now (stock effect or custom).

    One request at a time: the 2.4 GHz receiver drops answers when two or more
    are in flight (measured: 2 at once lost packets, 4 lost a third of them).
    A lost block is asked again after a short wait instead of a long timeout."""
    token = secrets.token_bytes(2)
    data = bytearray()
    wait = min(timeout, 0.3)
    for op in range(16, 29):
        packet = request(op, token)
        reply = None
        for _ in range(4):
            if device.write(b"\0" + packet) != 33:
                raise LinkError("Не удалось передать запрос")
            deadline = time.monotonic() + wait
            while time.monotonic() < deadline:
                got = bytes(device.read(32, max(1, int(1000 * (deadline - time.monotonic())))))
                if not got:
                    break
                if len(got) == 32 and got[:3] == packet[:3] and got[5:12] == packet[5:12]:
                    reply = got
                    break
            if reply is not None:
                break
        if reply is None:
            raise LinkError("Нет ответа от клавиатуры")
        if reply[3] != 0xA7:
            raise LinkError("Требуется прошивка Rainy Studio")
        data += reply[12:32]
    return bytes(data[:SIZE]), data[245], data[246]


def confirm_output(device, timeout=0.45):
    """The V0111 extension increments the counter immediately before LED encoding."""
    level, mode, first = status(device, timeout)
    if not level or not mode:
        raise LinkError("Профиль принят. Включи подсветку и увеличь яркость клавиатуры.")
    deadline = time.monotonic() + 1.5
    while time.monotonic() < deadline:
        time.sleep(0.05)
        if status(device, timeout)[2] != first:
            return
    raise LinkError("Профиль принят, но вывод на светодиоды пока не подтверждён.")


def drain(device):
    """Drop replies that arrived after an earlier timeout."""
    for _ in range(32):
        if not device.read(32, 1):
            return


class Link:
    """One open handle, reused between operations and reopened after errors."""

    def __init__(self):
        self.news = []  # for the journal
        self.idle = None  # minutes, kept by firmware V9
        self.minor = 0  # 2 = V9.2
        self.blobs = {}  # mixes read from the keyboard, by checksum
        self.device = None
        self.pid = None
        self.preferred = None
        self.note = ""
        self.cached = None  # firmware state from the last successful exchange
        self.streamer = Streamer()
        self.stage = Stage()
        self.smooth = True  # glide animation frames on firmware v3+
        self.mix = False  # a mix stored in the keyboard is switched on
        self.stock = False  # factory firmware: only what VIA offers

    @property
    def label(self):
        return PORTS[self.pid][1]

    beat = None     # when the render counter was read last, and what it said
    trouble = None  # why the link was closed, until it is open again
    TICKS = 100     # the counter makes 83 a second, or stands still

    def pulse(self):
        """Did the keyboard start anew since the last look? Its render counter
        begins at zero then. True, False, or None when nobody can tell."""
        count = int.from_bytes(status(self.device, self.timeout)[2], "little")
        now = time.monotonic()
        before, self.beat = self.beat, (now, count)
        if before is None or now - before[0] > 600:  # the counter has 16 bits
            return None
        return (count - before[1]) & 0xFFFF > (now - before[0]) * self.TICKS + 50

    def reopened(self):
        """A dropout may be over before anybody sees it: leave a note."""
        self.idle = None
        if self.streamer.version >= 9:
            try:
                state = mix_status(self.device, self.timeout)
                self.idle, self.minor = state["idle"], state["minor"]
            except (OSError, LinkError):
                pass
        if self.streamer.version < 8:
            return
        try:
            anew = self.pulse()
        except (OSError, LinkError):
            anew = None
        if self.trouble:
            what = {True: "it had restarted", False: "it had kept running"}.get(anew, "no telling whether it restarted")
            self.news.append(f"Link reopened, {self.label}, {what}. Before that {self.trouble}")
        self.trouble = None

    @property
    def timeout(self):
        return TIMEOUTS[self.pid]

    def close(self):
        self.cached = None
        self.mix = self.stock = False
        self.blobs.clear()
        self.idle = None
        self.minor = 0
        self.streamer.version = 0
        self.streamer.reset()
        self.stage.reset()
        if self.device is not None:
            try:
                self.device.close()
            except OSError:
                pass
        self.device = None
        self.pid = None

    def candidates(self):
        found = {}
        for d in hid.enumerate(0x320F):
            pid = d["product_id"]
            if (
                pid in PORTS
                and d["usage_page"] == 0xFF60
                and d["usage"] == 0x61
                and d["product_string"] == PORTS[pid][0]
            ):
                found.setdefault(pid, []).append(d["path"])
        for pid, paths in found.items():
            if len(paths) > 1:
                raise LinkError("Подключи только одну Rainy 75")
        order = sorted(found, key=lambda pid: (pid != self.preferred, pid != USB))
        return [(pid, found[pid][0]) for pid in order]

    def hello(self, attempts=3):
        drain(self.device)
        return exchange(
            self.device, request(0, secrets.token_bytes(2)), attempts, self.timeout
        )

    def open(self):
        """Returns the firmware state of the first port where the keyboard answers."""
        stock = None
        errors = []
        for pid, path in self.candidates():
            device = Device()
            try:
                device.open_path(path)
            except OSError as exc:
                errors.append(str(exc))
                continue
            self.device, self.pid = device, pid
            try:
                # A receiver without its keyboard never answers: keep it short.
                active = self.hello(attempts=2)
            except (OSError, LinkError) as exc:
                errors.append(str(exc))
                self.close()
                continue
            if active is None:
                stock = stock or (pid, path)
                self.close()
                continue
            try:
                self.streamer.version = version(device, self.timeout)
            except (OSError, LinkError) as exc:
                errors.append(str(exc))
                self.close()
                continue
            self.preferred = pid
            self.reopened()
            return active
        if stock:
            # Nobody has our firmware, so the factory one it is. Its handle stays
            # open: effects and the layout work through VIA.
            self.pid, path = stock
            self.device = Device()
            try:
                self.device.open_path(path)
            except OSError as exc:
                self.close()
                raise LinkError(str(exc)) from exc
            self.stock = True
            return None, self.label
        if errors:
            raise LinkError(errors[0])
        raise LinkError("Подключи приёмник или кабель USB")

    def state(self):
        """Opens or revalidates the link. Returns (active, stock_label)."""
        if self.device is not None:
            try:
                active = self.hello()
                if active is None and self.stock:
                    return None, self.label
                if active is not None and not self.stock:
                    return active, None
                # The firmware is another one now: look again what it can do.
                self.close()
            except (OSError, LinkError) as exc:
                self.trouble = self.trouble or f"the check failed: {exc}"
                self.close()
        result = self.open()
        return result if isinstance(result, tuple) else (result, None)

    def carrier(self, keep=False):
        """Makes sure the stock renderer runs, so custom colors become visible.
        keep: also after the keyboard was switched off."""
        from native import command, save, settings

        mode, level, _ = settings(self.device)
        changed = []
        if not mode:
            command(self.device, [7, 3, 2, CARRIER_MODE], 3)
            changed.append("эффект")
        if not level:
            command(self.device, [7, 3, 1, CARRIER_LEVEL], 3)
            changed.append("яркость")
        if changed and keep:
            save(self.device)
        if changed:
            from languages import tr
            self.note = tr("Цвета применены") + " · " + tr("Подсветка включена")

    def slots(self):
        """What the keyboard keeps. Reading takes a moment, so it is done once per mix."""
        found = []
        for n in range(SLOTS):
            state = slot_state(self.device, n, self.timeout)
            if state["filled"]:
                key = (n, state["length"], state["crc"])
                blob = self.blobs.get(key)
                if blob is None:
                    blob = slot_read(self.device, n, state["length"], state["crc"], self.timeout)
                state["blob"] = blob
            found.append(state)
        self.blobs = {(i, s["length"], s["crc"]): s["blob"]
                      for i, s in enumerate(found) if s.get("blob")}
        return found

    def choose(self, n):
        """Plays a stored mix, NOBODY = the stock effects."""
        if n != NOBODY:
            self.carrier(keep=True)
        try:
            ask(self.device, MIX_CHOOSE, bytes([n]), self.timeout, "V9")
        except WriteFailed as exc:
            self.note = str(exc) if n == NOBODY else self.unsaved()  # chosen all the same
        self.streamer.reset()
        self.stage.reset()
        transfer(self.device, None, self.timeout)
        self.mix, self.cached = n != NOBODY, False

    @staticmethod
    def unsaved():
        from languages import tr
        return tr("Микс играет, но не записался в память и пропадёт после выключения")

    def keep_mix(self, blob, slot=0):
        """Writes the constructor's mix into the keyboard and lets it play there."""
        if slot and self.streamer.version < 9:
            raise LinkError("Нужна прошивка V10. Она есть в настройках.")
        if self.streamer.version < 7:
            raise LinkError("Для записи микса нужна прошивка V7 или новее.")
        self.carrier(keep=True)
        self.blobs.clear()
        try:
            saved = upload(self.device, blob, self.timeout, slot)["saved"]
        except WriteFailed:
            saved = False  # the mix plays, the keyboard could not note the choice
        # Leave the stage: the program's last frame would cover the mix.
        self.streamer.reset()
        self.cached = None
        transfer(self.device, None, self.timeout)
        self.mix, self.cached = True, False
        if not saved:
            self.note = self.unsaved()

    def look_for_mix(self, off=False):
        """Refreshes self.mix. off: the stock effects were chosen, not the mix."""
        self.mix = False
        if self.streamer.version < 7:
            return
        state = mix_status(self.device, self.timeout)
        if off and (state["enabled"] or state["error"]):
            mix_off(self.device, self.timeout)
        else:
            self.mix = state["enabled"]

    ROUNDS = 20

    def inspect(self, stock):
        """Facts for the device page: the extension, the image, the speed of the answers."""
        port = stock or self.label
        info = {"port": port, "version": self.streamer.version, "crc": None, "times": [], "lost": 0}
        missed = 0
        if not stock:
            drain(self.device)
            for _ in range(self.ROUNDS):
                started = time.perf_counter()
                try:
                    exchange(self.device, request(0, secrets.token_bytes(2)), 1, self.timeout)
                except LinkError:
                    info["lost"] += 1
                    missed += 1
                    if missed == 3:
                        break
                else:
                    missed = 0
                    info["times"].append(1000 * (time.perf_counter() - started))
        if port == PORTS[USB][1]:
            from firmware import update
            try:
                with update.wired() as board:
                    info["crc"] = update.query(board)[::-1].hex()
            except OSError:
                pass  # the page shows the extension version instead
        return info

    def run(self, action, frame):
        self.note = ""
        if action in ("send", "restore", "reset", "animate", "effects", "keep_mix"):
            self.stage.reset()
        if action in ("animate", "mirror", "play") and self.device is not None and self.cached is not None:
            # Streaming: the data packets themselves prove the link, skip the hello.
            active, stock = self.cached, None
        else:
            active, stock = self.state()
            self.cached = None if stock else active
            if not active:
                self.streamer.reset()
                self.stage.reset()
        if action == "inspect":
            return stock or self.label, active, self.inspect(stock)
        if stock:
            if action not in VIA_ACTIONS:
                return stock, None, False
            from native import execute
            drain(self.device)
            return stock, None, execute(self.device, action, frame, False)
        label = self.label
        if action == "battery":
            if self.streamer.version >= 8:
                try:
                    if self.pulse():
                        self.news.append(f"The keyboard restarted, {label}, the link held")
                except LinkError:
                    pass  # the next one will do
            return label, active, battery(self.device, self.timeout) if self.streamer.version >= 6 else None
        if action == "mirror":
            return label, active, snapshot(self.device, self.timeout)
        if action in VIA_ACTIONS:
            from native import execute

            if action == "effects":
                # The native switch ends the custom session, even if a later
                # settings read fails. Never reuse its block cache.
                self.cached = None
                self.streamer.reset()
            drain(self.device)
            result = None
            if action == "effects" and self.streamer.version >= 7:
                from native import settings
                before = settings(self.device)[0]
                result = execute(self.device, action, frame, active)
                # Another effect was picked. Brightness and speed alone leave the mix on.
                self.look_for_mix(off=before != frame[0])
            else:
                result = execute(self.device, action, frame, active)
                if action == "settings":
                    self.look_for_mix()
            if action == "effects":
                self.cached = False
            return label, self.cached, result
        if action == "play":
            if self.streamer.version < 8:
                return label, active, False
            if not active:
                self.carrier()
            self.streamer.reset()
            try:
                self.stage.play(self.device, *frame, self.timeout)
            except Taken:
                self.mix, self.cached = True, False
                return label, False, TAKEN
            self.cached = True
            return label, True, True
        if action in ("rest", "lamp"):
            # One colour over whatever plays, until the program falls silent:
            # black for the idle light, any other for the test of the LEDs.
            if self.streamer.version < 8:
                return label, active, False
            if self.stage.blob != frame:
                from native import settings
                mode, level, _ = settings(self.device)
                if not mode or not level:
                    return label, active, False  # the light is off already
                self.streamer.reset()
            try:
                self.stage.play(self.device, frame, None, 100, self.timeout)
            except Taken:
                self.mix, self.cached = True, False
                return label, False, TAKEN
            return label, active, True
        if action == "keep_mix":
            self.keep_mix(*(frame if isinstance(frame, tuple) else (frame,)))
            return label, False, True
        if action in ("slots", "choose", "idle", "mix_keys"):
            if self.streamer.version < 9:
                raise LinkError("Нужна прошивка V10. Она есть в настройках.")
            if action == "slots":
                return label, active, self.slots()
            if action == "choose":
                self.choose(frame)
                return label, False, True
            if action == "idle":
                ask(self.device, MIX_IDLE, bytes([frame]), self.timeout, "V9")
                self.idle = frame
                return label, active, True
            from native import mix_keys
            drain(self.device)
            return label, active, mix_keys(self.device)
        if action == "restore" and not active and self.streamer.version >= 9:
            if mix_status(self.device, self.timeout)["taken"]:
                self.mix = True
                return label, False, TAKEN
        if action == "probe" or (action == "restore" and active):
            return label, active, False
        if action != "reset" and not active:
            self.carrier()
            self.streamer.reset()
        if action == "animate":
            streamer = self.streamer
            now = time.monotonic()
            if streamer.version >= 4:
                # Whole frames (every key changes at the same moment) and the
                # keyboard glides in a straight line for as long as the next
                # frame takes to arrive, so motion never stops between frames.
                budget = Streamer.BLOCKS
                gap = now - streamer.last_commit if streamer.last_commit else 0
                if 0 < gap < 1.0:
                    streamer.interval = gap if not streamer.interval else streamer.interval * 0.7 + gap * 0.3
                glide = round(streamer.interval * DRAWS_PER_SECOND * 1.1) if streamer.interval else 0
                glide = min(glide, 400) if self.smooth else 0
            else:
                # Older images: few blocks per frame keeps frames coming quickly.
                budget = 6 if self.pid == DONGLE else Streamer.BLOCKS
                glide = (3 if self.pid == DONGLE else 8) if self.smooth and streamer.version >= 3 else 0
            sent = streamer.send(self.device, frame, self.timeout, budget, glide)
            if sent:
                streamer.last_commit = now
            else:
                time.sleep(0.012)  # nothing changed: don't spin
            self.cached = True
            return label, True, streamer.shown
        self.streamer.reset()
        transfer(self.device, None if action == "reset" else frame, self.timeout)
        if action == "reset":
            self.look_for_mix(off=frame == "stock")
        self.cached = action != "reset"
        if action not in ("reset", "animate"):
            try:
                confirm_output(self.device, self.timeout)
            except (LinkError, OSError) as exc:
                raise DisplayWarning(label, str(exc)) from exc
        return label, action != "reset", True


LINK = Link()
# What the factory firmware can do as well.
VIA_ACTIONS = ("settings", "effects", "level", "color", "fn", "assign", "restore_keys", "macros", "macros_write")
TAKEN = "taken"  # the result when a mix key overruled the program
ACTIONS = (
    "animate", "probe", "send", "reset", "restore", "settings", "effects", "fn", "assign",
    "battery", "mirror", "level", "restore_keys", "color", "keep_mix", "play", "rest",
    "inspect", "lamp", "slots", "choose", "idle", "mix_keys", "macros", "macros_write",
)


def connect(action="probe", frame=None):
    if action not in ACTIONS:
        raise ValueError("Unknown action")
    if action in ("animate", "send", "restore") and (frame is None or len(frame) != SIZE):
        raise ValueError("Missing or incomplete frame")
    try:
        return LINK.run(action, frame)
    except (DisplayWarning, WriteFailed):
        raise
    except (OSError, LinkError) as first:
        LINK.trouble = LINK.trouble or f"{action} failed: {first}"
        LINK.close()
        # Writes that change persistent state are not repeated blindly.
        if action in ("assign", "effects", "level", "restore_keys", "color", "keep_mix", "mix_keys", "choose", "idle", "macros_write") or (action == "reset" and frame == "stock"):
            raise
        try:
            return LINK.run(action, frame)
        except (OSError, LinkError):
            LINK.close()
            raise first from None


def communicate(action="probe", frame=None):
    label, active, changed = connect(action, frame)
    if active is None:
        return label, "Заводская прошивка · доступен предпросмотр", False
    if not active:
        return label, "Штатные эффекты", True
    return label, "Цвета применены" if changed else "Свой профиль", True
