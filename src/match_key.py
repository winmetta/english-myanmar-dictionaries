"""The match key of the web page's Burmese → English lookup (winmetta-platform, docs/english-myanmar-dictionary.md §13).

A Burmese gloss and a reader's typed word are both turned into a key, and keys are compared. The page
computes the same key in TypeScript (`apps/web/src/lib/english-dictionary/reverse/match-key.ts`); both
sides are tested against `tests/vectors/match-key.json`, so change them together and bump KEY_VERSION.

The key is: the page's interim Burmese canonicalizer (`canonicalize` in `packages/myanmar-input`, a
port of the Pāḷi dictionary repository's function), then the shared search normalization
(`normalizeSearch` in `packages/search-text`: NFC, zero-width removal, ဥ folded to ဉ, Burmese digits to
ASCII, Latin diacritics folded, lower case), then every space removed. Display text is never changed.
"""
import re
import unicodedata

KEY_VERSION = 1
# Words after which a gloss is also found without them (reader types `ပြေး`, gloss is `ပြေးသည်`).
PARTICLES = ('သည်', 'သော', 'ခြင်း', 'များ')
# A stem needs at least this many code points left.
MIN_STEM = 2

_ZERO_WIDTH = re.compile('[\u200B-\u200D\uFEFF\u00AD]')
_RANK = {'\u103B': 1, '\u103C': 2, '\u103D': 3, '\u103E': 4, '\u1031': 5, '\u102D': 6, '\u102E': 6,
         '\u102F': 7, '\u1030': 7, '\u1032': 8, '\u102B': 9, '\u102C': 9, '\u1036': 10, '\u1037': 11,
         '\u103A': 12, '\u1038': 13}
_LEADING_E = re.compile(
    '(?<![\u1000-\u1021\u103B-\u103F\u1039])\u1031([\u1000-\u1021\u103F](?:\u1039[\u1000-\u1021\u1050-\u1055])*[\u103B-\u103E]*)')
_MISUSED_U = re.compile('\u1025(?=[\u102B\u102C\u1031\u1039\u103A\u103E]|\u1037\u103A)')
_STACK_AFTER_MARKS = re.compile('([\u102B-\u1038\u103B-\u103E]+)((?:\u1039[\u1000-\u1021\u1050-\u1055])+)')
_CLUSTER_OR_KINZI = re.compile(
    '\u1004\u103A\u1039|([\u1000-\u102A\u103F\u104E\u1050-\u1055](?:\u1039[\u1000-\u1021\u1050-\u1055])*)'
    '([\u102B-\u1032\u1036-\u1038\u103A-\u103E]{2,})')
_DIGITS = str.maketrans('၀၁၂၃၄၅၆၇၈၉', '0123456789')
_NON_BURMESE = re.compile('[^\u1000-\u109F]+')
_SPACES = re.compile(r'\s+')


def canonicalize(text):
    """Burmese syllables in canonical mark order (a port of the page's interim canonicalizer)."""
    text = unicodedata.normalize('NFC', _ZERO_WIDTH.sub('', text))
    text = _LEADING_E.sub('\\1\u1031', text)
    text = _MISUSED_U.sub('\u1009', text)
    while True:
        swapped = _STACK_AFTER_MARKS.sub('\\2\\1', text)
        if swapped == text:
            break
        text = swapped

    def order(match):
        base, marks = match.group(1), match.group(2)
        if base is None or marks is None:
            return match.group(0)
        kept = []
        for ch in marks:
            if ch not in kept or ch == '\u103A':
                kept.append(ch)
        return base + ''.join(sorted(kept, key=lambda c: _RANK.get(c, 99)))

    return unicodedata.normalize('NFC', _CLUSTER_OR_KINZI.sub(order, text))


def _fold_latin(run):
    stripped = ''.join(c for c in unicodedata.normalize('NFKD', run) if not unicodedata.category(c).startswith('M'))
    return unicodedata.normalize('NFC', stripped)


def match_key(text):
    """The key a gloss or a typed word is compared as."""
    text = canonicalize(text)
    text = unicodedata.normalize('NFC', text)
    text = re.sub('[\u200B-\u200D]', '', text).replace('ဥ', 'ဉ').translate(_DIGITS)
    text = _NON_BURMESE.sub(lambda m: _fold_latin(m.group(0)), text).lower()
    return _SPACES.sub('', text)


def stem_of(key):
    """The key without one trailing particle, or the key itself when it has none (or too little would be left)."""
    for particle in PARTICLES:
        if key.endswith(particle) and len(key) - len(particle) >= MIN_STEM:
            return key[:-len(particle)]
    return key
