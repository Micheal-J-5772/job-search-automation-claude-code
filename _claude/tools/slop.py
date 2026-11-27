"""AI-slop check for cover letters, CVs and any short prose.

Usage (from the project root):
    python -I _claude/tools/slop.py letter_<id>.json      # checks opening, why, mapping evidence, close
    python -I _claude/tools/slop.py some-file.txt         # checks plain text (e.g. a CV .txt)
    SLOP_SPELLING=us python -I _claude/tools/slop.py ...  # skip the British-spelling check

Rules adapted from se-uhd/ai-slop-skill, rules-general.md (CC BY 4.0, https://github.com/se-uhd/ai-slop-skill),
cut down for one-page cover letters and switched to British English. Nothing is fetched or installed.
Added after an AI detector flagged the letters' em dashes.

Two levels:
  FAIL - must be fixed before a letter goes out (em/en-dash glyphs, banned cover-letter phrases,
         American spelling unless SLOP_SPELLING=us, negative parallelism).
  WARN - a reason to re-read the passage, not proof of a defect (densities, hedges, rhythm). Leave a
         passage that already reads well; never rewrite only to move a count.
Exit code 1 if any FAIL.
"""
import json
import os
import re
import sys

# Their requirement is quoted verbatim in the mapping, so only your own words are checked there.
DASHES = {"—": "em dash", "–": "en dash", "―": "horizontal bar"}

FAIL_PHRASES = [
    # cover-letter clichés
    r"i am (?:so |very )?(?:excited|thrilled|delighted) to", r"\bi am writing to\b", r"\bpassionate about\b",
    r"\bperfect fit\b", r"\bunique opportunity\b", r"\bproven track record\b", r"\bresults[- ]driven\b",
    r"\bteam player\b", r"\bhit the ground running\b", r"\bwealth of (?:experience|knowledge)\b",
    r"\bkeen to\b", r"\bdream (?:job|role)\b", r"\bwould be a great asset\b", r"\bgo-getter\b",
    r"\bfast-paced\b", r"\bever-evolving\b", r"\bcutting[- ]edge\b", r"\bgame[- ]changer\b", r"\bsynergy\b",
    r"\bspearhead(?:ed|ing)?\b",
    # catalogue tropes named in the repo
    r"\bdelve\b", r"\btapestry\b", r"\btestament to\b", r"\brealm\b", r"\bjourney\b",
    # formulaic openings and closings (G.no-formulaic-openings / -closings)
    r"^in today'?s\b", r"\bin an era of\b", r"\bin the (?:realm|world) of\b", r"\bin conclusion\b",
    r"\bin summary\b", r"^overall,",
    # phrases to avoid (G.phrases-to-avoid) and padding (G.sentence-padding)
    r"\bearns? its (?:keep|place)\b", r"\bpull its weight\b", r"\bin order to\b", r"\bdue to the fact that\b",
    r"\bhas the ability to\b", r"\bit is important to note\b", r"\bend result\b",
    # metacommentary (G.no-metacommentary)
    r"\bmore on this below\b", r"\bit helps to\b",
    # figurative language (G.no-figurative-language)
    r"\blow-hanging fruit\b", r"\bmove the needle\b", r"\bdouble-edged sword\b", r"\bat the end of the day\b",
    r"\bis the backbone of\b",
]
RESTRICTED = {  # G.restricted-words, plus magic adverbs; WARN with the plain alternative
    "utilise": "use", "utilize": "use", "leverage": "use", "facilitate": "help", "foster": "encourage",
    "streamline": "simplify", "underscore": "stress", "harness": "use", "encompass": "cover",
    "navigate": "handle", "landscape": "field", "nuanced": "detailed", "multifaceted": "varied",
    "intricate": "complex", "meticulous": "careful", "transformative": "(only if it really was)",
    "seamless": "smooth", "seamlessly": "smoothly", "robust": "(say what made it reliable)",
    "pivotal": "key", "honed": "built", "dynamic": "(say what changes)", "quietly": "(cut)",
    "truly": "(cut)", "genuinely": "(cut)", "deeply": "(cut)", "incredibly": "(cut)",
    "showcase": "show", "orchestrate": "run", "unlock": "allow", "empower": "let",
}
BRITISH = os.environ.get("SLOP_SPELLING", "gb").lower() != "us"
AMERICAN = [  # G.american-english inverted: flags American spellings for British-English writers
    r"\b\w+(?:iz|yz)(?:e|es|ed|ing|ation|ations)\b", r"\bcolor", r"\bbehavior", r"\bcenter\b", r"\bdefense\b",
    r"\bfavor", r"\bprogram\b(?! (?:code|file))", r"\bmodeling\b", r"\blabeled\b", r"\btraveled\b",
    r"\bcatalog\b", r"\banalog\b", r"\bfulfill\b", r"\benroll\b",
]
AMERICAN_OK = {"size", "sized", "seize", "prize", "capsize"}
NEG_PARALLEL = [  # trope catalogue "negative parallelism"
    r"\bnot (?:just|only|merely|simply)\b[^.]*\bbut\b", r"\bisn'?t (?:just|only)\b", r"\bnot \w+ but \w+",
    r", not (?:just )?\w+[,.]", r"\bmore than just\b", r"\bnot because\b[^.]*\bbut because\b",
]
HEDGES = r"\b(?:may|might|could|perhaps|possibly|somewhat|to some extent|arguably)\b"
TRANSITIONS = r"\b(?:moreover|furthermore|additionally|notably|crucially|importantly|conversely)\b"
ANNOUNCED = r"\b(?:there are|here are) (?:two|three|four|five) (?:reasons|ways|things|points)\b"


def units(path):
    """[(label, text, is_own_words)] - for a letter JSON, the requirement half of each pair is theirs."""
    if path.lower().endswith(".json"):
        L = json.load(open(path, encoding="utf-8"))
        out = [("opening", L.get("opening", ""), True), ("why", L.get("why", ""), True)]
        for i, (req, ev) in enumerate(L.get("mapping", []), 1):
            out += [("mapping %d (their words)" % i, req, False), ("mapping %d" % i, ev, True)]
        if L.get("close"):
            out.append(("close", L["close"], True))
        return out
    text = open(path, encoding="utf-8").read()
    return [("para %d" % (i + 1), p, True) for i, p in enumerate(re.split(r"\n\s*\n", text)) if p.strip()]


def sentences(t):
    return [s for s in re.split(r"(?<=[.!?])\s+", t.strip()) if s]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    fails, warns = [], []
    us = units(sys.argv[1])
    own = [(lab, t) for lab, t, mine in us if mine]
    for lab, t, mine in us:
        for g, name in DASHES.items():
            if g in t:
                (fails if mine else warns).append("%s: %s glyph %s x%d - use a full stop, comma, colon or \"such as\""
                                                  % (lab, name, g, t.count(g)))
    for lab, t in own:
        low = t.lower()
        for s in sentences(low):
            for p in FAIL_PHRASES:
                m = re.search(p, s)
                if m:
                    fails.append("%s: cliché/padding %r" % (lab, m.group(0)))
            for p in NEG_PARALLEL:
                m = re.search(p, s)
                if m:
                    fails.append("%s: negative parallelism %r - state the positive claim" % (lab, m.group(0)))
            if re.search(ANNOUNCED, s):
                warns.append("%s: announced count - drop the number, state the first item" % lab)
        for w in re.findall(r"[a-z']+", low):
            if w in RESTRICTED:
                warns.append("%s: %r - plainer: %s" % (lab, w, RESTRICTED[w]))
        for p in (AMERICAN if BRITISH else []):
            for m in re.finditer(p, low):
                if m.group(0) not in AMERICAN_OK:
                    fails.append("%s: American spelling %r" % (lab, m.group(0)))
        if len(re.findall(HEDGES, low)) > 2:
            warns.append("%s: %d hedges - keep only those the evidence needs" % (lab, len(re.findall(HEDGES, low))))
        if len(re.findall(TRANSITIONS, low)) > 1:
            warns.append("%s: stacked transition words" % lab)
        lens = [len(s.split()) for s in sentences(t)]
        for i in range(len(lens) - 2):
            if max(lens[i:i + 3]) - min(lens[i:i + 3]) <= 5 and min(lens[i:i + 3]) > 6:
                warns.append("%s: three sentences of near-equal length (%s) - check the rhythm" % (lab, lens[i:i + 3]))
                break
        if t.count(";") > 1:
            warns.append("%s: %d semicolons - a full stop usually reads better" % (lab, t.count(";")))
    whole = " ".join(t for _, t in own)
    words = max(len(whole.split()), 1)
    marks = whole.count(";") + len(re.findall(r":(?!\d)", whole))
    if marks > 5:
        warns.append("whole letter: %d semicolons/colons in %d words (aim for 5 or fewer per page)" % (marks, words))
    triples = len(re.findall(r"\b[\w-]+(?: [\w-]+)?, [\w-]+(?: [\w-]+)?,? and [\w-]+", whole))
    if triples > 3:
        warns.append("whole letter: %d 'X, Y and Z' lists - check for rule-of-three padding" % triples)
    for f in fails:
        print("FAIL  " + f)
    for w in warns:
        print("WARN  " + w)
    print("%d fail, %d warn" % (len(fails), len(warns)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
