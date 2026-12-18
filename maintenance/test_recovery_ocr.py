"""Regression on local Dec 18 recordings; run(bot_module, frame_directory)."""
import threading
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
from PIL import Image, ImageDraw


async def run(bot, frame_directory):
    frames = Path(frame_directory)
    for name, expected in (('zh1', 'жа'), ('zh2', 'дж'), ('zh3', 'еж')):
        for size in ((1280, 720), (1920, 1080), (2560, 1417)):
            reader = bot.Reader()
            sample = Image.open(frames/(name+'.png')).resize(size)
            assert await reader.read(sample) == expected, (name, size, reader.last)
    # This capture has a rejected ЕЛЬ. At least one immutable prefix glyph
    # fails shape matching but is recognized by Windows OCR.
    sample = Image.open(frames/'reject.png').convert('RGB')
    reader = bot.Reader()
    await reader.read(sample)
    row = reader.last['card_row']
    assert len(row) == 3 and reader.last['turn_icon']['present']
    assert any(not reader.template_glyph(bot.extract_card(sample, box)) for box in row[:2])
    # Simulate the game's suffix deletion by retaining and centering the same
    # two photographed cards. Every subsequent read still runs the real OCR.
    cleared = sample.copy()
    ImageDraw.Draw(cleared).rectangle((480, 280, 800, 370), fill=(80, 90, 90))
    cleared.paste(sample.crop((row[0][0], row[0][1], row[1][2], row[1][3])), (591, 302))
    for changed in (False, True):
        reader = bot.Reader()
        reader.active_prompt = 'ел'
        reader.prompt_input_started = True
        current = [sample]
        calls, deleted = [], []
        stop = threading.Event()
        def grab(region):
            calls.append(1)
            if len(calls) > 5:
                stop.set()
            image = current[0]
            return NS(size=image.size, rgb=image.tobytes())
        def clear(count, *args, **kwargs):
            deleted.append(count)
            current[0] = cleared
            return True
        with patch.dict(bot.__dict__, game_window=lambda: (123, {}), can_type=lambda *a: True,
                        clear_suffix=clear):
            result = await bot.recover_field(reader, NS(grab=grab), 123,
                                             'аб' if changed else 'ел', stop,
                                             0, lambda s: None, fast=True)
        assert result is (not changed), (changed, calls, deleted, reader.last)
        assert deleted == ([] if changed else [1]), (changed, deleted)
        assert len(calls) <= 5, 'Recovery must clear promptly without waiting for user edits'
    print('PASS: 9 real Ж prompt checks; real OCR fallback clears only suffix; changed prefix untouched')
