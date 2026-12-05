# Translator brief (34 F: seven more languages)

Languages: `mr` Marathi, `ta` Tamil, `te` Telugu, `kn` Kannada, `bn` Bengali, `ml` Malayalam, `ur` Urdu (right to left).

## The files

| File | What it is |
|---|---|
| `en.json` | The source: `{id: English}`, 2,715 texts (2,006 app screens, 709 server texts). Translate these. |
| `hi.json` | The Hindi in use today. Use it for tone and word choice, not as the source. |
| `ar.json` | The Arabic in use today. Urdu translators can check meaning with it. |
| `meta.json` | For each id: `max` (most characters), `placeholders`, `employee_facing`, `where` it is shown, and sometimes `note`. |

## Who reads the texts

Factory workers and office staff in India and the Gulf, often on a phone and in a hurry. Many have little schooling.

- Use simple, everyday spoken words, not formal or literary ones. Short sentences.
- Use the words people really say at work. Loan words are fine when people use them (for example "shift", "overtime", "payslip").
- Use forms that work for both men and women.
- Be polite and plain, the way `hi.json` is.

## Rules (the merge script checks the first five)

1. **Placeholders:** copy `{name}`, `{date}`, `{lop:g}`, `{{` and `}}` exactly as they are. Do not translate them. You may move them in the sentence.
2. **Digits:** use only 0-9. Do not use native digits (०-९, ௦-௯, ౦-౯, ೦-೯, ০-৯, ൦-൯, ۰-۹).
3. **Length:** stay within `max` from `meta.json`. It counts Unicode characters, and vowel signs count too. These limits are WhatsApp button and list titles (20 / 24) and descriptions (72).
4. **No empty texts.** One exception: an English text that is empty (`""`). It is the part of a sentence after a value, so put what your word order needs there, or leave it empty.
5. **Your own script:** every text must be in your language's script. The only exceptions are texts that are only codes, like `PF` or `{hours} h`.
6. **Keep these terms as they are:** PF, ESI, UAN, WPS, OTP, PAN, IBAN, TDS, GST, HRA, CTC, LOP, ITI, PDF, QR, ID, HR, AI, SMS, WhatsApp, eNPS, Aadhaar, Emirates ID, Iqama.
7. **Money, dates and times:** the app fills these in through placeholders, so do not add currency signs or date formats. The ids ending in `#0`…`#11` under `MONTHS`, and those under `WEEKDAYS`, are month and day names. Give short forms where the English is short ("Jan", "Mon").
8. **What a worker types to the WhatsApp bot:** keep the example in English, inside its quotes. For example `"payslip October"`, `"12 Dec"`, `"tomorrow"`, START and STOP. The bot reads these words.
9. **Line breaks:** keep a `\n` wherever the English has one.
10. **Split sentences:** `_pre` / `_post` (and similar) keys are the parts of one sentence around a value. Read them together, and see how `hi.json` splits them.
11. **Reference English:** when `meta.json` says `"en_ref": true`, the app keeps no English for that text. The English there is only a reference.

## Per language

- **Marathi:** write real Marathi, not Hindi. The two share a script, and `hi.json` is there only for tone.
- **Bengali:** standard Bangla, in Bengali script.
- **Urdu:** Urdu script that reads well in Nastaliq, right to left. Use Urdu words and spelling, not Arabic: ٹ ڈ ڑ ں ے ہ ھ گ پ چ. Use Urdu punctuation (۔ ، ؟) and Latin digits.

## What to hand in

One UTF-8 JSON file, `docs/i18n_src/<code>.json`. It is a flat object `{id: text}` with **every id of `en.json`**:

- the same ids
- strings only
- no comments
- no extra keys

You may instead write it in parts as `docs/i18n_src/<code>/*.json`; the parts are read together.

Check your file before handing it in. This only reads, it writes nothing:

```
backend/.venv/Scripts/python backend/scripts/i18n_merge.py check --langs <code>
```

Fix every **error** it reports. Read each **warning**: it may be fine. For example, a term not kept can be fine when people really say it another way.
