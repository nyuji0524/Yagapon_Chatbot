"""Account-separated PCM batches. Model times refer to compressed audio."""

import re
import struct

from bot.recording import PCM_BYTES_PER_SECOND as BPS

MAX_BATCH_BYTES = 140 * BPS
STAMP = re.compile(r"^\s*\[?(\d{1,2}):([0-5]\d)(?:[.,]\d+)?\]?\s*[:：-]?\s*")
REPEATED = re.compile(r"(.{1,16}?)\1{11,}")


def read_batch(read, parts):
    return b"".join(read(part) for part in parts)


def weak_signal(audio):
    """Sample stereo PCM at 400 Hz for a conservative review flag, never delete."""
    if len(audio) < 10 * BPS:
        return False
    windows = len(audio) // (BPS // 10)
    active = 0
    for index in range(windows):
        start = index * (BPS // 10)
        energy = 0
        for offset in range(start, start + BPS // 10, BPS // 400):
            left, right = struct.unpack_from("<hh", audio, offset)
            energy += left * left + right * right
        if energy >= 80 * 150**2:
            active += 1
    return active * 4 < windows


def repetitive(text):
    clean = "".join(STAMP.sub("", line) for line in text.splitlines())
    return bool(REPEATED.search(re.sub(r"\s+", "", clean)))


def batches(segments, limit):
    pending, sizes, result = {}, {}, []
    for part in segments:
        uid = part.user_id
        size = part.end - part.start
        if pending.get(uid) and sizes[uid] + size > limit:
            result.append(pending.pop(uid))
            sizes[uid] = 0
        pending.setdefault(uid, []).append(part)
        sizes[uid] = sizes.get(uid, 0) + size
    return sorted(result + list(pending.values()), key=lambda b: getattr(b[0], "received_at_ns", 0))


def shifted(lines, seconds):
    def shift(match):
        t = int(match[1]) * 60 + int(match[2]) + seconds
        return f"[{t // 60:02}:{t % 60:02}] "

    return ["\n".join(STAMP.sub(shift, line) for line in text.splitlines()) for text in lines]


def timeline_lines(parts, texts, label, origin, *, review=False):
    elapsed = 0
    index = 0
    cursor = 0
    total = sum(p.end - p.start for p in parts)
    for text in texts:
        for line in text.splitlines():
            match = STAMP.match(line)
            if match:
                position = (int(match[1]) * 60 + int(match[2])) * BPS
                if cursor <= position < total:
                    cursor = position
                line = line[match.end() :]
            line = re.sub(r"^Speaker\s*\d+\s*[:：]\s*", "", line.strip(), flags=re.I)
            if not line:
                continue
            while index + 1 < len(parts) and elapsed + parts[index].end - parts[index].start <= cursor:
                elapsed += parts[index].end - parts[index].start
                index += 1
            part = parts[index]
            offset = (getattr(part, "received_at_ns", origin) - origin) / 1e9 + (cursor - elapsed) / BPS
            seconds = max(0, int(offset))
            stamp = f"[{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}] " if origin else ""
            if review:
                line = "[低音量・要確認] " + line
            yield offset, f"{stamp}[{label}]: {line}"
