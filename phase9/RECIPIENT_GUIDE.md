# HOW TO READ A LAKEWATCH ALERT

One page. For anyone receiving these. No satellite knowledge needed.

---

## What the system does

Every few days, a European satellite photographs Bellandur. LakeWatch measures
**how much of the lake's central water area is open water** and tells you when
that has **changed and stayed changed**.

It does **not** tell you why anything changed.

---

## The five lines at the top of every alert

| line | what it means |
|---|---|
| **1. What happened** | one sentence: did the open water shrink, expand, or did nothing change |
| **2. Where and how much** | the share of the central water area that is open water, with a range |
| **3. How sure** | `high`, `medium` or `low`, and how confident the satellite reading is |
| **4. What is not claimed** | the cause is not observed — the system never says why |
| **5. What to check** | a suggestion, not an instruction |

## The four labels

| label | meaning | what to do |
|---|---|---|
| **CRITICAL** | open water shrank and stayed shrunk | look at the lake; compare with the previous clear image |
| **WARNING** | more open water appeared and stayed | note it; no action usually needed |
| **WATCH** | an early signal of change before the water area moved | none; it is recorded for the trend |
| **PENDING** | the reading was too close to the line to call | nothing decided; the next clear image may settle it |
| **NO_DATA** | no usable satellite picture | **not** the same as "nothing changed" — we could not see the lake |

## Looking at the picture

* **Left panel** is what your eye would see. **Right panel** is a special view
  where plants show up bright red and water shows up black. They are the same
  place at the same moment.
* The **yellow boxes** are the areas that triggered the alert.
* **"Mostly covered by vegetation-like material"** means it looks like plants
  from space. It does not mean a particular plant.

## What this system cannot see

* **Cloud and haze** — on a cloudy day there is no reading, and a `NO_DATA`
  alert is issued instead of a guess.
* **Anything smaller than about 160 m** — narrow channels, small mats and thin
  films are invisible at this resolution.
* **Plants under the water** — submerged vegetation reads as open water.
* **Why something happened** — no cause is ever inferred. Sewage, encroachment,
  construction and plant growth all look identical to this instrument.
* **The monsoon** — June to September has almost no usable images and the system
  deliberately stays quiet. Quiet in the monsoon is **not** good news.

## Two things worth remembering

1. **"Nothing unusual" does not always mean "lots of open water."** Bellandur is
   normally mostly covered for years at a time. In that case a fully covered lake
   is the expected state, and the summary says so.
2. **A range, not a number.** "About 40% (range 37% to 43%)" is honest; the single
   number on its own is not.

## If you disagree with an alert

There is a short feedback form (`phase9/feedback_schema` in the project). Saying
an alert was wrong is useful and does not change the system automatically — a
person reviews it on a schedule.