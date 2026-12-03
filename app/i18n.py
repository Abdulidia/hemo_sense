"""Arabic / English interface switch.

The Arabic text in the code is the key: `_("نص عربي")` returns the English entry
from `translations.EN` when the visitor picked English, and the Arabic text
otherwise. A string without an English entry simply stays Arabic.

Keys may hold named fields (`"تم ربط حسابك بالطبيب {name}."`), filled from
keyword arguments. Keys with bare `{}` fields are patterns: they translate text
that was already built in Arabic, such as the rule explanations stored with each
test (`"HGB = 10.2 g/dL أقل من حدّ فقر الدم (12.0)"`).
"""
from __future__ import annotations

import re

from flask import has_request_context, session

from .translations import EN

LANGS = ("ar", "en")
DEFAULT = "ar"

_PATTERNS = [
    (re.compile("^" + "(.+?)".join(re.escape(p) for p in ar.split("{}")) + "$", re.S), en)
    for ar, en in EN.items() if "{}" in ar
]


def get_lang() -> str:
    if has_request_context():
        lang = session.get("lang")
        if lang in LANGS:
            return lang
    return DEFAULT


def _(text, **kw):
    if text is None:
        return text
    text = str(text)
    if get_lang() == "en":
        en = EN.get(text)
        if en is None:
            for rx, tmpl in _PATTERNS:
                m = rx.match(text)
                if m:
                    en = tmpl.format(*(_(g) for g in m.groups()))
                    break
        if en is not None:
            text = en
    return text.format(**kw) if kw else text
