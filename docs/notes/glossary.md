# Glossary: one word for each thing

What brAIn's own words mean, in code and on the screen. Use the word on the left for that thing and for nothing else; where the screen says something different, the second column has it.

Part of the project notes (see `CLAUDE.md` › *Where the notes are*).

| Word | On the screen | What it is | Lives in |
|---|---|---|---|
| **Finding** | Problem, Tidy-up | One thing brAIn thinks is wrong with the house, from a house check, a card or the Resident. It ends once: Wrong, Done, To Do or fixed. | `findings_store.py` |
| **Guess** (hypothesis) | Question | Something brAIn believes and wants a yes or no on. Yes makes it a fact. | `hypotheses.py` |
| **Fact** | a line in Knowledge | Something known about the house, with a subject and a source. The source of truth; `memory.md` and the house book are written from facts. | `facts_store.py` |
| **House page** | a page in the House book | Everything known about one room, system or device, written from the facts and automations. Never a source itself. | `house_pages.py` |
| **Proposal** | Suggestion | An automation, scene or playbook brAIn could set up. Accepting one writes it. | `proposals.py` |
| **Idea** | Idea | An insight card brAIn could make for you. Not an automation: that is a proposal. | `ideas.py` |
| **To-do item** | To Do | Work you accepted. It came from a finding or was typed. | `todo_store.py` |
| **Case** | a card on Needs you | Any of the above shown as one feed. A read-model: it stores nothing but its snoozes. | `cases.py` |
| **Insight card** ("card" alone, in code) | Card | A report Claude writes on a schedule or when asked. | `areas/cards.py` |
| **Dashboard card** | Card on a dashboard | A Lovelace card in Home Assistant. Always with the word "dashboard" or "Lovelace". | `brain/custom_components/` |
| **Check** | House check | A rule that costs nothing and files findings. Never a Claude run. | `checks/` |
| **Signal** | — | Something that happened, waiting to be looked at. | `signals.py` |
| **Look** (first look) | — | The cheap run that decides whether signals are worth anyone's time. | `areas/resident_look.py` |
| **Investigation** | "brAIn looked into this" | The stronger run a look can ask for. It ends in a finding, or in nothing. | `areas/resident_cases.py` |
| **The Resident** | — (never on screen) | Signals, looks and investigations together. | `resident.py` |
| **Correction** | what you said on a card | Your reason for calling something wrong, kept so the rule changes. | `corrections.py` |
| **Settled** | Ignored, Done in History | Answered. It is not raised again unless you restore it. | `findings_store.py` |
| **Snooze** | Snooze | Not an answer: it comes back. | `cases.py` |
| **Tell** | Tell brAIn | One instruction about one dashboard card. | `morph/service/tell.py` |
| **Area** (in the panel's code) | — | One file of the panel's server. A room is a "room" on screen and an `area_id` in Home Assistant. | `brain/panel/areas/` |
