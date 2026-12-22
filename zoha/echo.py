"""
Echo guard: stops a song, a video or Zoha's own voice from being mistaken for you. Optional; needs
    pip install -r requirements-extras.txt

  speakers ─► Windows loopback (PyAudioWPatch) ─► what is playing ─┐
  mic      ─► AudioHub ───────────────────────────────────────────┼─► SpeexDSP echo filter (pyaec) ─► speech recognition
                                                                   └─► WebRTC AEC3 (pywebrtc-audio) ─► "was that you?"

Two filters, because each is good at one half. Speex is gentle: your words stay clear, but some of the song is left over.
WebRTC removes the speakers almost completely, but it also swallows words you say over them. So Speex's sound is what
Zoha understands, and WebRTC only answers whether anyone in the room spoke at all.

Nothing is recorded, saved or sent. Without the packages, or if the loopback can't be opened, Zoha listens as before.
"""

from __future__ import annotations

import collections
import logging
import threading
import time
from typing import Callable, Optional

import numpy as np

log = logging.getLogger("zoha.echo")

RATE = 16000
FRAME = 512
HOLD_FRAMES = 3            # the mic is held back ~100 ms so the speaker sound is always known before its echo arrives
MAX_BACKLOG = RATE // 2    # more than this waiting = the two clocks drifted apart, so skip ahead
ECHO_TAIL = RATE // 4      # echoes up to 250 ms long
QUIET_FRAMES = 16          # ~0.5 s without speaker sound: its echo has died away
LOUD = 0.003               # about -50 dB: something is audibly playing
ONLY_ECHO_DB = -18.0       # WebRTC took this much off the loudest moments → only the speakers. In tests your voice stays
                           # above -15 and speaker sound falls below -18; when in doubt we keep it, so you're never ignored
RECHECK_SEC = 30.0         # quiet this long → look again which speaker is the default (headset plugged in, ...)


class Resampler:
    """Any rate, any channels → 16 kHz mono, in a stream (keeps its place between blocks)."""

    def __init__(self, rate: int, channels: int):
        self.channels = max(1, int(channels))
        self.step = rate / RATE
        n = np.arange(-48, 49)
        fc = 7200 / rate if rate > RATE else 0.45
        self.fir = np.sinc(2 * fc * n) * np.hamming(len(n))
        self.fir /= self.fir.sum()
        self.tail = np.zeros(len(n) - 1)
        self.last = 0.0
        self.pos = 1.0     # next output position, counted from `last` (which is index 0)

    def __call__(self, data: np.ndarray) -> np.ndarray:
        x = np.asarray(data, dtype=np.float64).reshape(-1, self.channels).mean(axis=1)
        if not len(x):
            return np.zeros(0, np.float32)
        buf = np.concatenate([self.tail, x])
        self.tail = buf[-(len(self.fir) - 1):]
        y = np.concatenate([[self.last], np.convolve(buf, self.fir, "valid")])
        at = np.arange(self.pos, len(y) - 1 + 1e-9, self.step)
        self.pos = (at[-1] + self.step if len(at) else self.pos) - (len(y) - 1)
        self.last = float(y[-1])
        return np.interp(at, np.arange(len(y)), y).astype(np.float32)


def _rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64))))


def _int16(x: np.ndarray) -> list:
    return (np.clip(x, -1.0, 1.0) * 32767).astype(np.int16).tolist()


def make(settings) -> Optional["EchoGuard"]:
    """The guard, running, or None (switched off, packages missing, or not on Windows)."""
    if not getattr(settings, "echo_guard", True):
        return None
    try:
        guard = EchoGuard()
    except Exception as e:  # noqa: BLE001 - optional packages
        log.info("Echo guard off (%s). To add it: pip install -r requirements-extras.txt", type(e).__name__)
        return None
    return guard if guard.start() else None


class EchoGuard:
    """clean(mic_frame) → the frame without the speaker sound; was_you(n) → did anyone speak in the last n frames?
    One instance per microphone; call both from the microphone thread."""

    def __init__(self):
        from pyaec import Aec                        # these raise when the extras aren't installed
        from pywebrtc_audio import AudioProcessor

        self._gentle = Aec(FRAME, ECHO_TAIL, RATE, False)
        self._strict = AudioProcessor(sample_rate=RATE, echo_cancellation=True)
        self._lock = threading.Lock()
        self._far: "collections.deque[np.ndarray]" = collections.deque()
        self._waiting = 0
        self._held: "collections.deque[np.ndarray]" = collections.deque()
        self._log: "collections.deque[tuple]" = collections.deque(maxlen=RATE * 60 // FRAME)   # (mic, strict, speaker) loudness
        self._quiet = QUIET_FRAMES
        self._last_far = time.time()
        self._source = None

    # ── what the speakers play ──
    def feed(self, block: np.ndarray) -> None:
        """16 kHz mono speaker sound, from the loopback thread."""
        with self._lock:
            self._far.append(block)
            self._waiting += len(block)
            while self._waiting > MAX_BACKLOG:
                self._waiting -= len(self._far.popleft())
        self._last_far = time.time()

    def _take(self) -> np.ndarray:
        out = np.zeros(FRAME, np.float32)     # silence when nothing is playing (Windows then sends nothing at all)
        n = 0
        with self._lock:
            while n < FRAME and self._far:
                b = self._far.popleft()
                k = min(len(b), FRAME - n)
                out[n:n + k] = b[:k]
                if k < len(b):
                    self._far.appendleft(b[k:])
                n += k
            self._waiting -= n
        return out

    # ── the microphone ──
    def clean(self, frame: np.ndarray) -> Optional[np.ndarray]:
        """The cleaned frame from ~100 ms ago (None while the first few are held back)."""
        self._held.append(np.asarray(frame, dtype=np.float32))
        if len(self._held) <= HOLD_FRAMES:
            return None
        mic, far = self._held.popleft(), self._take()
        strict = self._strict.process(mic, far)
        self._log.append((_rms(mic), _rms(strict), _rms(far)))
        out = self._gentle.cancel_echo(_int16(mic), _int16(far))
        self._quiet = 0 if self._log[-1][2] > LOUD / 10 else self._quiet + 1
        if self._quiet > QUIET_FRAMES:
            return mic              # nothing is playing, so there is nothing to remove: the untouched mic is best
        return np.asarray(out, dtype=np.float32) / 32768.0

    def was_you(self, frames: int) -> bool:
        """False only when the speakers were playing and nothing else is left once their sound is taken out."""
        rows = np.array(list(self._log)[-max(1, frames):])
        if not len(rows) or np.count_nonzero(rows[:, 2] > LOUD) < max(3, len(rows) * 0.1):
            return True
        top = lambda col: float(np.sort(rows[:, col])[-5:].mean()) + 1e-9   # noqa: E731 - the loudest ~160 ms
        return bool(20 * np.log10(top(1) / top(0)) > ONLY_ECHO_DB)

    # ── Windows loopback ──
    def start(self) -> bool:
        try:
            self._source = Loopback(self.feed, lambda: time.time() - self._last_far)
            self._source.start()
            return True
        except Exception as e:  # noqa: BLE001 - listening must work without it
            log.info("Echo guard off: can't hear the speakers (%s)", e)
            self._source = None
            return False

    def stop(self) -> None:
        if self._source:
            self._source.stop()
            self._source = None


class Loopback:
    """Listens to the default speaker through WASAPI loopback, and follows it when the default changes."""

    def __init__(self, on_audio: Callable[[np.ndarray], None], quiet_for: Callable[[], float]):
        self.on_audio, self.quiet_for = on_audio, quiet_for
        self._pa = self._stream = None
        self._name = ""
        self._stop = threading.Event()

    def _open(self) -> None:
        import pyaudiowpatch as pa

        p = pa.PyAudio()
        try:
            dev = p.get_default_wasapi_loopback()
            rate, ch = int(dev["defaultSampleRate"]), int(dev["maxInputChannels"])
            to16k = Resampler(rate, ch)

            def callback(data, frames, info, status):
                try:
                    self.on_audio(to16k(np.frombuffer(data, dtype=np.float32)))
                except Exception:  # noqa: BLE001 - never raise into PortAudio
                    pass
                return (None, pa.paContinue)

            stream = p.open(format=pa.paFloat32, channels=ch, rate=rate, input=True, frames_per_buffer=rate // 100,
                            input_device_index=dev["index"], stream_callback=callback)
        except Exception:
            p.terminate()
            raise
        self._pa, self._stream, self._name = p, stream, dev["name"]
        log.info("Echo guard listening to %s (%d Hz)", dev["name"], rate)

    def _close(self) -> None:
        stream, p, self._stream, self._pa = self._stream, self._pa, None, None
        for fn in ([stream.stop_stream, stream.close] if stream else []) + ([p.terminate] if p else []):
            try:
                fn()
            except Exception:  # noqa: BLE001
                pass

    def start(self) -> None:
        self._open()
        threading.Thread(target=self._follow, name="zoha-loopback", daemon=True).start()

    def _follow(self) -> None:
        checked = time.time()
        while not self._stop.wait(2.0):
            if self.quiet_for() < 5 or time.time() - checked < RECHECK_SEC:
                continue
            checked = time.time()
            try:
                self._close()      # PortAudio only sees a new default speaker when it starts again
                self._open()
            except Exception as e:  # noqa: BLE001
                log.debug("loopback not available right now: %s", e)
        self._close()

    def stop(self) -> None:
        self._stop.set()
