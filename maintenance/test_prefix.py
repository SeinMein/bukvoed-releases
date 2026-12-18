"""Integration checks against a loaded packaged bot, without OS input.

run(bot_module, frame_directory) uses local recording fixtures 10/14/18/35/54
from recording_20261217_204555_975564_002.mp4. These stay private/local.
"""
import asyncio
from pathlib import Path
import tempfile
import threading
from types import FunctionType, SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from PIL import Image


def cell(value):
    return (lambda: value).__closure__[0]


async def run(bot, frame_directory):
    frames = Path(frame_directory)
    expected = {'10': 'си', '14': 'ру', '18': 'аб', '35': 'мы', '54': 'аб'}
    checked = 0
    for name, prefix in expected.items():
        for size in ((1280, 720), (1920, 1080), (2560, 1417)):
            reader = bot.Reader()
            observed = await reader.read(Image.open(frames/(name+'.png')).resize(size))
            assert observed == prefix, (name, size, observed)
            assert reader.last['prompt_length'] == 2
            gate = bot.TurnGate()
            assert not gate.observe(prefix, 1.)
            assert gate.observe(prefix, 1.5)
            checked += 1
    reader = bot.Reader()
    assert not await reader.read(Image.open(frames/'0.png')), 'Opponent must never trigger input'
    assert not await reader.read(Image.open(frames/'21.png')), 'Entered word is not a two-card prompt'

    # A two-card word typed after a known one-card prompt must not be re-read.
    reader = bot.Reader()
    reader.active_prompt = 'р'
    reader.prompt_input_started = True
    assert not await reader.read(Image.open(frames/'14.png'))
    assert reader.last['state'] == 'word_in_field'

    # Execute the real worker coroutine, with only capture/OS actions mocked.
    # A one-letter bank contains a shorter wrong candidate before the pair.
    for prompt, candidates, expected_word, sent_argument in (
            ('ру', ['рак', 'рум', 'рулон'], 'рум', 'ум'),
            ('р', ['рак', 'руна', 'рулон'], 'рак', 'рак')):
        stop = threading.Event()
        sent, confirmed = [], []
        class Reader:
            def __init__(self):
                self.last = dict(turn_icon={'present': True}, card_row=[(0, 0, 1, 1)]*len(prompt),
                                 error_slots=[False]*5, rejection_text='', state='ready')
                self.last_glyph = None
            async def read(self, *args, **kwargs):
                return prompt
            async def letter_choices(self, *args, **kwargs):
                return []
        class Capture:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def grab(self, region): return NS(size=(2, 2), rgb=b'\0'*12)
        class Gate:
            previous = sent = None
            count = 2
            def observe(self, *args): return True
            def mark(self, value): self.sent = value
        def send_word(word, *args, **kwargs):
            sent.append(word)
            return True
        async def confirm_input(reader, capture, hwnd, stopped, word):
            confirmed.append(word)
            return True
        with tempfile.TemporaryDirectory() as directory:
            ledger = bot.WordLedger(Path(directory)/'ledger.json')
            app = NS(stopped=stop, diagnostics=NS(event=lambda s: None, frame=lambda *a: False),
                     pace_mode=bot.PACE_MODES[0], play_mode=bot.PLAY_MODES[0],
                     restart_mode=bot.RESTART_MODES[2], extra_mode=bot.EXTRA_MODES[0],
                     word_order=bot.WORD_ORDERS[1], notify=lambda s: None)
            context = dict(bank={'р': candidates}, delay=0, learning=NS(lock=threading.RLock(), revision=0),
                           ledger=ledger, mode='Unicode', nickname='', self=app,
                           tracker=NS(wait_idle=lambda t: None), new_ledger=lambda: ledger)
            env = dict(bot.__dict__)
            env.update(Reader=Reader, TurnGate=Gate, TurnTimer=lambda p: NS(seconds=lambda image: 2),
                       mss=NS(mss=Capture), game_window=lambda: (123, {}), can_type=lambda *a: True,
                       move_cursor_off_cards=lambda *a: None, send_word=send_word,
                       confirm_input=confirm_input, press=lambda *a: stop.set())
            def no_artificial_pause(*args):
                raise AssertionError('Accelerated mode must not plan pauses or intentional typos')
            env['paced_input'] = no_artificial_pause
            loop = next(c for c in bot.App.run.__code__.co_consts if getattr(c, 'co_name', '')=='loop')
            fn = FunctionType(loop, env, closure=tuple(cell(context[n]) for n in loop.co_freevars))
            await asyncio.wait_for(fn(), 2.)
            assert sent == [sent_argument], (prompt, sent)
            assert confirmed == [expected_word], (prompt, confirmed)
            assert ledger.counts()['attempted'] == 1

    # Recovery removes only the suffix, verifies two cards twice and refuses
    # to delete anything when the immutable prefix changes.
    for changed in (False, True):
        row = [[0, 0, 40, 50], [40, 0, 80, 50], [80, 0, 120, 50]]
        reader = NS(last={}, template_glyph=lambda image: 'а' if changed else 'р')
        # Per-position template output is supplied independently of the image.
        glyphs = iter(('а', 'б') if changed else ('р', 'у'))
        reader.template_glyph = lambda image: next(glyphs)
        async def read(image, **kwargs):
            reader.last = {'turn_icon': {'present': True}, 'card_row': row}
            return 'ру' if len(row) == 2 else ''
        reader.read = read
        deleted = []
        def clear(count, *args, **kwargs):
            deleted.append(count)
            del row[-count:]
            return True
        capture = NS(grab=lambda region: NS(size=(1280, 720), rgb=b'\0'*(1280*720*3)))
        with patch.dict(bot.__dict__, game_window=lambda: (123, {}), can_type=lambda *a: True,
                        clear_suffix=clear, row_quality=lambda row: {'complete': True}):
            result = await bot.recover_field(reader, capture, 123, 'ру', threading.Event(),
                                             0, lambda s: None, fast=True)
        assert result is (not changed)
        assert deleted == ([] if changed else [1]), (changed, deleted)
    print(f'PASS: {checked} real OCR pair checks at three resolutions; opponent/input guards; '
          'actual worker pair/single selection and suffix sending; prefix-preserving recovery')
