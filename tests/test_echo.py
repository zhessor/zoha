import queue
import types

import numpy as np
import pytest

from zoha import audio as A
from zoha import echo as E


def voice(seconds, seed):
    """Speech-like noise: bursts of coloured sound with gaps."""
    r = np.random.default_rng(seed)
    n = int(seconds * E.RATE)
    x = np.convolve(r.standard_normal(n), np.hanning(12), "same")
    knots = np.arange(0, n + 2000, 2000)
    env = np.interp(np.arange(n), knots, r.random(len(knots)) ** 2)
    x = x * env
    return (x / np.sqrt(np.mean(x ** 2)) * 0.05).astype(np.float32)


@pytest.fixture
def guard():
    pytest.importorskip("pyaec")
    pytest.importorskip("pywebrtc_audio")
    return E.EchoGuard()


def play(guard, far, near):
    room = np.zeros(1600)
    room[40], room[300], room[900] = 0.8, 0.3, 0.1
    mic = np.convolve(far, room)[: len(far)]
    mic = np.concatenate([np.zeros(1600), mic])[: len(far)] + near
    out = []
    for a in range(0, len(far) - E.FRAME, E.FRAME):
        guard.feed(far[a:a + E.FRAME].astype(np.float32))
        y = guard.clean(mic[a:a + E.FRAME].astype(np.float32))
        if y is not None:
            out.append(y)
    return mic, np.concatenate(out)


def test_speaker_sound_is_recognised_as_not_you(guard):
    far = voice(8, 1)
    mic, out = play(guard, far, np.zeros(len(far)))
    assert guard.was_you(60) is False
    assert np.sqrt(np.mean(out[-32000:] ** 2)) < 0.5 * np.sqrt(np.mean(mic[-32000:] ** 2))


def test_you_are_heard_over_the_speakers(guard):
    far = voice(8, 1)
    near = np.zeros(len(far))
    near[-32000:] = voice(2, 9)
    play(guard, far, near)
    assert guard.was_you(60) is True


def test_nothing_playing_changes_nothing(guard):
    near = voice(3, 5)
    _, out = play(guard, np.zeros(len(near), np.float32), near)
    assert guard.was_you(60) is True
    assert np.array_equal(out[:40000], near[:40000])


@pytest.mark.parametrize("rate,ch", [(48000, 2), (44100, 2), (16000, 1), (96000, 8), (8000, 1)])
def test_resampler_keeps_time_and_pitch(rate, ch):
    r = E.Resampler(rate, ch)
    t = np.arange(rate) / rate
    x = np.repeat(np.sin(2 * np.pi * 440 * t)[:, None], ch, axis=1)
    y = np.concatenate([r(x[a:a + rate // 100].reshape(-1)) for a in range(0, rate, rate // 100)])
    assert abs(len(y) - 16000) <= 2
    assert abs(np.argmax(np.abs(np.fft.rfft(y[1000:9000]))) * 2 - 440) <= 2
    assert abs(np.abs(y[4000:12000]).max() - 1) < 0.05


def test_backlog_is_limited(guard):
    for _ in range(1000):
        guard.feed(np.zeros(160, np.float32))
    assert guard._waiting <= E.MAX_BACKLOG


def _hub(echo, frames, heard):
    s = types.SimpleNamespace(audio_device_index=None, mic_gain=1.0, vad_threshold=0.5, vad_end_silence_ms=300, max_utterance_sec=20)
    hub = A.AudioHub(s, on_utterance=heard.append, echo=echo)
    hub.segmenter.vad = type("V", (), {"__call__": lambda self, f: 1.0 if np.abs(f).max() > 0.01 else 0.0, "reset": lambda self: None})()
    todo = list(frames)

    class Q:
        def get(self, timeout=None):
            if not todo:
                hub._run = False
                raise queue.Empty
            return todo.pop(0)
    hub._q, hub._run, hub._stream = Q(), True, object()
    hub._worker()
    return hub


FRAMES = [np.full(512, 0.2, np.float32)] * 20 + [np.zeros(512, np.float32)] * 20


def test_hub_drops_what_only_the_speakers_said():
    for you in (True, False):
        heard = []
        _hub(types.SimpleNamespace(clean=lambda f: f, was_you=lambda n: you, stop=lambda: None), FRAMES, heard)
        assert len(heard) == int(you)


def test_a_broken_filter_never_costs_you_the_mic():
    def boom(f):
        raise RuntimeError("x")
    heard, stopped = [], []
    hub = _hub(types.SimpleNamespace(clean=boom, was_you=lambda n: False, stop=lambda: stopped.append(1)), FRAMES, heard)
    assert hub.echo is None and stopped and len(heard) == 1


def test_off_or_not_installed_is_fine(monkeypatch):
    assert E.make(types.SimpleNamespace(echo_guard=False)) is None
    monkeypatch.setitem(__import__("sys").modules, "pyaec", None)
    assert E.make(types.SimpleNamespace(echo_guard=True)) is None
