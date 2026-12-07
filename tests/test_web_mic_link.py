"""The browser's microphone (firmware/web_runner/page_link.py, MicLink): the
page's word gives the `mic` driver a microphone at the clips' rate, a holder
makes the page stream and its samples reach the recorder the boards use
(runtime/editors/clip_record.py), and a refusal at the browser's prompt
takes the microphone away from a take under way."""

import base64
import os
import sys
from array import array

import pytest

from runtime import devices, moybyte
from runtime import moy_mic as N

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "firmware", "web_runner"))
import page_link  # noqa: E402
from runtime import clip_record  # noqa: E402


@pytest.fixture(autouse=True)
def _no_mic():
    devices.grants = devices.console = None     # a console an earlier test built
    N.reset()
    yield
    if N.owner():
        moybyte.end(N.owner())
    N.reset()


class _Host(clip_record.RecordHost):
    kept = None

    def rec_kept(self, pcm):
        self.kept = pcm

    def rec_hear(self, pcm):
        pass


class _Ws:
    def mark_dirty(self):
        pass


_WS = _Ws()


def _pcm(samples):
    return base64.b64encode(array("h", samples).tobytes()).decode()


def test_the_pages_word_is_the_microphone():
    page = page_link.PageLink()
    assert not clip_record.can_record()
    page.heard(_WS, {"type": "page", "mic": 1})
    assert clip_record.can_record() and moybyte.mic.rate() == page_link.MIC_RATE == 11025
    page.heard(_WS, {"type": "page", "mic": 0})
    assert not clip_record.can_record() and devices.api("mic") is None


def test_a_take_streams_the_pages_samples_into_the_recorder():
    page = page_link.PageLink()
    page.heard(_WS, {"type": "page", "mic": 1})
    assert page.drain() is None, "nothing asked while no one holds it"
    host = _Host()
    host.rec_open()
    host.rec("go")
    assert host.recorder.on and moybyte.mic.holder() != 0
    assert page.drain() == [{"do": "mic", "on": True}]
    tone = [12000 if (i // 25) % 2 else -12000 for i in range(2000)]
    page.heard(_WS, {"type": "page", "pcm": _pcm(tone)})
    assert host.rec_tick()
    assert list(host.recorder.frames) == tone, "the page's rate is the clips': no resampling"
    host.rec("go")
    assert not host.recorder.on and host.rec_take is not None
    assert page.drain() == [{"do": "mic", "on": False}]
    host.rec("keep")
    assert host.kept == host.rec_take and len(host.kept) == 2 * len(tone)


def test_samples_with_no_holder_are_dropped():
    page = page_link.PageLink()
    page.heard(_WS, {"type": "page", "mic": 1})
    page.heard(_WS, {"type": "page", "pcm": _pcm([5] * 100)})
    assert N.pending() == 0


def test_a_refusal_at_the_prompt_ends_the_take():
    page = page_link.PageLink()
    page.heard(_WS, {"type": "page", "mic": 1})
    host = _Host()
    host.rec_open()
    host.rec("go")
    assert page.drain() == [{"do": "mic", "on": True}]
    page.heard(_WS, {"type": "page", "mic": 0})
    host.rec_tick()
    assert not host.recorder.on and host.rec_error == "No microphone"
    assert N.owner() == 0
    assert devices.MIC[0] == 0, "the recording sign went with it"
    assert page.drain() == [{"do": "mic", "on": False}]
    assert not clip_record.can_record()
