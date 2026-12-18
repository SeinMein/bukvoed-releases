"""Read immutable one/two-letter prompts and preserve them during retries."""


def template_glyph(self, part):
    def original(self, part):
        raise RuntimeError('The release builder must install the original matcher')

    value = original(self, part)
    evidence = self.last.get('template', {})
    # The current outlined Ж scores about .132 with a .106 lead over Ш.
    # Allow a modest distortion only with a much stronger separation.
    if not value and evidence.get('score', 1) <= .15 and evidence.get('margin', 0) >= .08:
        return evidence['letter']
    return value


async def read_glyph(self, part):
    async def original(self, part):
        raise RuntimeError('The release builder must install the original glyph reader')

    key = part.size, part.tobytes()
    cache = getattr(self, 'glyph_cache', None)
    if cache is None:
        cache = self.glyph_cache = {}
    if key in cache:
        value, evidence = cache[key]
        self.last['template'] = dict(evidence)
        self.last.setdefault('letter_raw', []).append(dict(source='glyph_cache', glyphs=[value]))
        return value
    value = await original(self, part)
    if value and len(value) == 1:
        if len(cache) >= 128:
            cache.clear()
        cache[key] = value, dict(self.last.get('template', {}))
    return value


async def _read(self, image, nickname, check_rejection):
    async def original(self, image, nickname, check_rejection):
        raise RuntimeError('The release builder must install the original reader')

    value = await original(self, image, nickname, check_rejection)
    last = self.last
    last['prompt_length'] = 1
    if not last.get('turn_icon', {}).get('present'):
        self.active_prompt = None
        self.prompt_input_started = False
        return value
    row = last.get('card_row', [])
    active = getattr(self, 'active_prompt', None)
    if value and len(value) == 1:
        self.active_prompt = value
        return value
    # Once a one-letter prompt has been seen, a second card is input text.
    # Never reinterpret our own two-letter answer as a new two-letter prompt.
    if len(row) != 2 or (active and len(active) == 1
                        and getattr(self, 'prompt_input_started', False)):
        return value
    if not row_quality(row).get('complete'):
        return value
    cards = image.resize((1280, 720), Image.Resampling.LANCZOS).convert('RGB')
    header = crop_relative(cards, (.22, .06, .78, .145), 2)
    signature = np.asarray(header.convert('L').resize((160, 24))) > 210
    cached = getattr(self, 'pair_header_cache', None)
    now = time.monotonic()
    if (cached and now-cached[0] < 1.5
            and float(np.mean(signature != cached[1])) < .035):
        pair_heading = cached[2]
    else:
        text = await self.text(header, self.ru)
        normal = ''.join(c for c in text.casefold() if c.isalpha())
        pair_heading = 'напиш' in normal and 'этибукв' in normal
        self.pair_header_cache = (now, signature, pair_heading)
        last['prompt_header'] = text
    if not pair_heading:
        return value
    letters, evidence = [], []
    for position, box in enumerate(row):
        part = extract_card(cards, box)
        char = await self.read_glyph(part)
        evidence.append(dict(position=position, letter=char,
                             template=dict(last.get('template', {}))))
        if not char or len(char) != 1 or char not in ALPHABET:
            last.update(state='letter_unreadable', prompt_length=2, prompt_glyphs=evidence)
            return None
        letters.append(char)
    prompt = ''.join(letters)
    self.active_prompt = prompt
    self.last_glyph = part
    last.update(state='ready', letter=prompt, prompt=prompt, prompt_length=2,
                prompt_glyphs=evidence, tile=[round(v*1.5) for v in
                    (row[0][0], row[0][1], row[-1][2], row[-1][3])])
    return prompt


async def recover_field(reader, capture, hwnd, initial, stopped, delay, notify,
                        urgent, fast, turbo):
    """Remove only the entered suffix, verifying the whole original prompt."""
    count_confirmed = 0
    absent_since = None
    deadline = time.monotonic() + 8
    while not stopped.is_set() and time.monotonic() < deadline:
        window = game_window()
        if window is None or window[0] != hwnd or not can_type(hwnd, stopped):
            return None
        shot = capture.grab(window[1])
        image = Image.frombytes('RGB', shot.size, shot.rgb)
        prompt = await reader.read(image, check_rejection=True)
        present = reader.last.get('turn_icon', {}).get('present')
        row = reader.last.get('card_row', [])
        if not present:
            if absent_since is None:
                absent_since = time.monotonic()
            if time.monotonic()-absent_since >= .75:
                return False
        else:
            absent_since = None
            if len(row) == len(initial):
                if prompt and word_key(prompt) != word_key(initial):
                    return False
                count_confirmed = count_confirmed+1 if prompt == initial else 0
                if count_confirmed >= 2:
                    return True
            elif len(row) > len(initial) and row_quality(row).get('complete'):
                # Check the immutable prefix before deleting anything. A changed
                # prompt means a new turn; no Backspace must cross that boundary.
                cards = image.resize((1280, 720), Image.Resampling.LANCZOS)
                observed = []
                for box in row[:len(initial)]:
                    part = extract_card(cards, box)
                    char = reader.template_glyph(part)
                    if not char:
                        char = await reader.read_glyph(part)
                    observed.append(char)
                if all(observed) and word_key(''.join(observed)) != word_key(initial):
                    return False
                if not all(observed):
                    if stopped.wait(.04):
                        return False
                    continue
                suffix = len(row)-len(initial)
                notify(f'Очистка: видно {len(row)} букв, удаляю {suffix}; сохраняю «{initial.upper()}».')
                if not clear_suffix(suffix, hwnd, delay, stopped, fast=fast, turbo=turbo):
                    return False
                count_confirmed = 0
        if stopped.wait(.035 if fast or turbo else .1):
            return False
    return False
