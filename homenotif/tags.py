"""Tags such as balcony or pets, from what a site states about a flat and from the text of the ad.

A tag is True (has it), False (the ad says it doesn't) or absent (not mentioned, or unclear). When a negative
word stands near a feature and no rule explains it, the tag is left out: a missing tag is better than a wrong one.
Texts are French, German, Italian or English. tests/test_tags.py holds the sentences these rules were made for.
"""
import re

WORDS = {
    "balcony": r"balcons?|terrasses?|loggias?|balkone?n?|terrassen|loggien|balcon[ei]|terrazz[ae]|balcon(?:y|ies)|terraces?",
    # not "balcon donnant sur le jardin"
    "garden": r"(?<!des )(?<!sur le )(?<!sur les )(?<!sur un )jardins?(?! d[’']enfants?| d[’']hiver| botanique| public)|jardinets?|gärten|(?<!auf den )(?<!in den )garten(?:sitzplatz|anteil)?"
              r"|giardin[oi]|gardens?",
    "parking": r"(?:places?|pl\.?) de parcs?|places? de (?:stationnement|parking)|parkings?|stationnement"
               r"|(?:aussen|außen|innen|tiefgaragen|auto|garagen)?-?(?:park|abstell|einstell)pl(?:atz|ätze|ätzen)"
               r"|post[oi] (?:auto|macchina)|parchegg(?:i|io)|parking (?:spaces?|spots?|lots?)",
    "garage": r"garages?|garage[- ]?box|(?:tiefgaragen?|einstellhallen?|garagen)(?:pl(?:atz|ätze))?|autorimess[ae]"
              r"|(?:places? de parc|parkings?) (?:int[ée]rieure?s?|souterraine?s?)",
    "lift": r"ascenseurs?|lifts?|aufz[uü]ge?|fahrstuhl|ascensor[ei]|elevators?",
    "pets": r"animaux(?: domestiques| de compagnie)?|chiens?|chats?|haustier(?:e|en|haltung)?|tierhaltung|hunde?|katzen?"
            r"|animali(?: domestici)?|cani|gatti|pets?|dogs?|cats?",
}
NAMES = ("floor", *WORDS)
# "-" before a word: "rez-de-jardin" is a floor, "Tiefgaragen-Parkplatz" is parking
WORD_RES = {tag: re.compile(rf"(?<![\w{'' if tag == 'parking' else '-'}])(?:{words})(?!\w)", re.I)
            for tag, words in WORDS.items()}

# "not included in the rent", "uncovered": the flat does have it
EXTRA_RE = re.compile(
    r"(?:n[’']est pas|pas|non|nicht|not)\s+(?:\w+\s+){0,2}?(?:compris|inclus|inbegriffen|enthalten|inklusiv|included"
    r"|compres[oaie]|contractuel|couvert|überdacht|gedeckt|covered)\w*(?:\s+(?:dans|im|in|nel)\s+\w+)?", re.I)
# negative words that say nothing about a feature
IDIOM_RE = re.compile(r"\b(?:sans|aucun|ohne|kein|no|senza)\s+(?:vis-[àa]-vis|marches?|escaliers?)", re.I)
# Words that end what a "no" before them is about: "sans vis-à-vis avec balcon", "aucun vis-à-vis depuis le balcon"
_LINK = r"(?:avec|mit|with|con|depuis|sur|dans|grâce|auf|vom|von|from|on|seulement|nur|only|souci|problème|problem)\b"
NO_BEFORE_RE = re.compile(
    r"(?:\bpas\s+possible\s+(?:de\s+louer\s+|d[’']avoir\s+)?(?:de\s+|d[’']\s*)?"
    r"|\bpas\s+(?!l[ae]s?\b)(?:d[’'e]\s*)?|\bdépourvue?s?\s+d[e’']\s*"
    r"|\b(?:n[’']accept|n[’']autoris)\w+\s+pas\s+"
    r"|\b(?:sans|aucune?s?|ni|kein(?:e|en|er|em|erlei)?|ohne|weder|noch|nicht\s+(?:möglich|über)|nessun[oa]?|senza|né"
    r"|non\s+(?:c[’']è|ci\s+sono|dispone\s+di|ha)|without|nor?|neither|not\s+(?:possible|have|any|accept|allow))\s+)"
    rf"(?:(?!{_LINK})[\w’'-]+\s+){{0,3}}$", re.I)
NO_AFTER_RE = re.compile(
    r"^(?:\s+[\w’'-]+){0,5}?\s*[:(]?\s*(?:interdit|prohib|verboten|untersagt|unerwünscht|viet|forbidden|exclus?\b"
    r"|déjà louée|bereits (?:vermietet|vergeben)|already (?:rented|taken)|keiner?\s+vorhanden"
    r"|(?:pas|non|nicht|not|no|none)\s+(?:\w+\s+){0,2}?(?:accept|autoris|admis|permis|toléré|souhait|erlaubt|gestattet"
    r"|möglich|erwünscht|zugelassen|vorhanden|verfügbar|dispon|available|allowed|permitted|ammess|consentit|possible"
    r"|prévu|gemietet)|(?:non|no|nein|keine?r?|aucune?)\s*(?:$|[,;)]))", re.I)
NEGATIVE_RE = re.compile(
    r"(?<!deux )(?<!quelques )\bpas\b|\b(?:sans|aucune?s?|ni|non(?!-)|kein\w*|ohne|nicht|weder|nessun\w*|senza|no(?!-)|not"
    r"|cannot|without|never|jamais|plus de|interdit\w*|verboten)\b|n[’']t\b", re.I)
# what separates a negative word from a feature it isn't about
BREAK_RE = re.compile(r"[,;:()]|\b(?:avec|mit|with|con)\b", re.I)

PETS_YES = (r"accept|autoris|admis|bienvenu|permis|toléré|possible|erlaubt|willkommen|gestattet|möglich|erwünscht"
            r"|zugelassen|ammess|consentit|benvenut|allowed|welcome|permitted|friendly|:\s*(?:oui|ja|sì|si|yes)\b|ok\b")
PETS_YES_AFTER_RE = re.compile(rf"^[^,;]{{0,45}}?(?:{PETS_YES})", re.I)
PETS_YES_BEFORE_RE = re.compile(r"\b(?:accept|autoris|allow|ammess)\w*[\s:]+(?:[\w’'-]+\s+){0,3}$", re.I)
PETS_NO_BEFORE_RE = re.compile(r"\b(?:interdi\w+|verboten)[\s:]+(?:[\w’'-]+\s+){0,3}$", re.I)
PUBLIC_RE = re.compile(r"public|öffentlich|pubblic", re.I)

ABBREVIATION_RE = re.compile(r"\b(ext|int|env|evtl|ca|fr|pl|min|resp|inkl|excl|exkl|incl|ch|rte|av|st|app|m)\.", re.I)
SENTENCE_RE = re.compile(
    r"[.!?](?=\s|$)(?!\s*(?:stock|og|obergeschoss|etage)\b)|[\n;•*|]|\s[-–—]\s"
    r"|\s(?=(?:mais|aber|jedoch|sondern|but|ma|par contre|en revanche|cependant)\b)", re.I)
LIST_RE = re.compile(r"\s*(?:,|/|\b(?:et|ni|ou|und|oder|or|and|o|e)\b)\s*(?:de |d[’'])?", re.I)

FLOOR_RE = re.compile(r"\b(\d{1,2})\s*(?:er|ère|e|è|ème|eme|ième|ᵉ|\.)\s*(?:et dernier )?(?:étage|etage|stock|og|obergeschoss)\b",
                      re.I)
FLOOR_RANGE_RE = re.compile(r"\b\d{1,2}\s*(?:er|e|è|ème|eme|ième|\.)?\s*(?:au|à|et|ou|bis|und|oder|-)\s*\d{1,2}\s*(?:e|è|ème|eme|ième|\.)"
                            r"\s*(?:étage|etage|stock|og|obergeschoss)\b", re.I)
GROUND_RE = re.compile(r"\brez\b|\b(?:erdgeschoss|parterre|parterrewohnung|hochparterre)\b", re.I)


def _sentences(text):
    text = ABBREVIATION_RE.sub(r"\1 ", text.replace("\\-", "\n").replace("**", " "))
    text = re.sub(r"[ \t]*\n[ \t]*(?=[a-zéèàüöä(])", " ", text)  # a line broken in the middle of a sentence
    return [s.strip() for s in SENTENCE_RE.split(text) if s.strip()]


def _doubtful(before, after):
    """Is there a negative word near the feature that may be about it?"""
    return bool(NEGATIVE_RE.search(BREAK_RE.split(before[-60:])[-1]) or NEGATIVE_RE.search(BREAK_RE.split(after[:50])[0]))


def _mentions(tag, sentence):
    """True, False or None (says nothing certain) for each time `sentence` names the feature."""
    sentence = EXTRA_RE.sub(" ", IDIOM_RE.sub(" ", sentence))
    found, end = [], 0
    for m in WORD_RES[tag].finditer(sentence):
        before, after = sentence[:m.start()], sentence[m.end():]
        no = bool(NO_BEFORE_RE.search(before) or NO_AFTER_RE.search(after))
        if not no and found and found[-1] is False:
            no = bool(LIST_RE.fullmatch(sentence[end:m.start()]))  # "sans balcon, terrasse ni loggia"
        if no or (tag == "pets" and PETS_NO_BEFORE_RE.search(before)):
            value = False
        elif _doubtful(before, after):
            value = None
        elif tag == "pets":
            value = True if PETS_YES_AFTER_RE.search(after) or PETS_YES_BEFORE_RE.search(before) else None
        elif tag in ("parking", "garage") and PUBLIC_RE.search(before[-25:] + after[:15]):
            value = None
        else:
            value = True
        found.append(value)
        end = m.end()
    return found


def _excerpt(sentence, pattern, size=160):
    sentence = re.sub(r"\s+", " ", sentence)
    if len(sentence) <= size:
        return sentence
    m = pattern.search(sentence)
    start = max(0, (m.start() if m else 0) - size // 2)
    return ("…" if start else "") + sentence[start:start + size].strip() + ("…" if start + size < len(sentence) else "")


def from_text(tag, text):
    """(value, the sentence that says so), or (None, "")."""
    evidence = {}
    for sentence in _sentences(text):
        for value in _mentions(tag, sentence):
            if value is not None:
                evidence.setdefault(value, _excerpt(sentence, WORD_RES[tag]))
    if tag == "pets" and len(evidence) == 2:
        return None, ""  # e.g. cats yes, dogs no
    for value in (True, False):  # "no indoor parking, outdoor parking CHF 50" has parking
        if value in evidence:
            return value, evidence[value]
    return None, ""


def floor_from_text(title, description):
    """(floor, the sentence that says so). 0 is the ground floor. None if the text names several floors."""
    for text in (title, description):
        if FLOOR_RANGE_RE.search(text):
            break
        floors = {}
        for sentence in _sentences(text):
            for m in FLOOR_RE.finditer(sentence):
                floors.setdefault(int(m[1]), _excerpt(sentence, FLOOR_RE))
            if GROUND_RE.search(sentence):
                floors.setdefault(0, _excerpt(sentence, GROUND_RE))
        if len(floors) == 1:
            return next(iter(floors.items()))
        if floors:
            break
    return None, ""


def tag(listing):
    """{name: {"value": True, False or the floor number, "why": where it comes from}} for a Listing."""
    stated = f"{listing.source.capitalize()} feature list"
    text = f"{listing.title}\n{listing.description}"
    tags = {}
    floor, why = (listing.floor, stated) if listing.floor is not None else floor_from_text(listing.title, listing.description)
    if floor is not None:
        tags["floor"] = {"value": floor, "why": why}
    features = set(listing.features)
    for name in WORDS:
        value, why = from_text(name, text)
        if value is None and name in features:
            value, why = True, stated
        if value is not None:
            tags[name] = {"value": value, "why": why}
    # the ad says there's no parking for this flat: the garage in the list is the building's
    if not tags.get("parking", {}).get("value", True) and tags.get("garage", {}).get("why") == stated:
        del tags["garage"]
    # Flatfox has a single "balcony or garden" feature: a balcony, unless the text only speaks of a garden
    if "balcony_or_garden" in features and "balcony" not in tags and not tags.get("garden", {}).get("value"):
        tags["balcony"] = {"value": True, "why": f"{stated} (balcony or garden)"}
    return tags
