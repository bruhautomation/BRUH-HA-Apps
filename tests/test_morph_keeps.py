"""What the household wrote for Morph is never lost without a word: its lines
in LEARNED.md, an edit made in Home Assistant right after brAIn's, and what a
Restore of the dashboard has no business touching.

Morph's service reads its folders from the environment when it is imported and
its modules have everyday names (paths, store), so the stories run in a Python
of their own: one for all three, because starting it is the slow part."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
RUN = """
import json, sys, traceback
import yaml
import paths, gitrepo, learning, lovelace
gitrepo.ensure()
went_wrong = {}
for name, story in json.load(sys.stdin).items():
    try:
        exec(story, dict(globals()))
    except Exception:
        went_wrong[name] = traceback.format_exc()
print(json.dumps(went_wrong))
"""

STORIES = {
    "lines_a_person_wrote_in_learned_md_survive_a_new_lesson": """
mine = ['* Never hide the coffee machine', '1. Keep the garage door first', 'We never use the attic fan.']
paths.LEARNED.write_text('\\n'.join(['# What this household has taught Morph', '', *mine, '']))
learning.add_lesson('Doors are listed by floor', 'tell')
kept = paths.LEARNED.read_text()
for words in ('Never hide the coffee', 'Keep the garage door', 'never use the attic fan', 'Doors are listed'):
    assert words in kept, kept
""",
    "an_edit_in_home_assistant_right_after_brains_is_kept": """
shared = paths.LL_APPLY.parent / 'lovelace'
shared.mkdir(parents=True, exist_ok=True)
paths.write_json(shared / 'morphed.json', {'keys': ['d']})
def board(text): return {'views': [{'title': 'H', 'cards': [{'type': 'markdown', 'content': text}]}]}
def in_ha(text): paths.write_json(shared / 'd.json', {'key': 'd', 'config': board(text), 'hash': ''})
in_ha('first'); lovelace.sync(0)
paths.write_text(lovelace.file_of('d'), lovelace.dump(board('brain'), 'd')); lovelace.sync(1)
sent = paths.LL_APPLY / 'd.json'
assert sent.exists(); sent.unlink()
in_ha('person')                      # saved before Morph saw its own change arrive
for now in (2, 40, 80): lovelace.sync(now)
assert not sent.exists(), sent.read_text()
assert 'person' in lovelace.file_of('d').read_text()
""",
    "a_restore_leaves_the_households_own_files_alone": """
kept = paths.DASHBOARDS_DIR / 'd.yaml'
kept.parent.mkdir(exist_ok=True)
def save(title, lesson):
    paths.DASHBOARD.write_text(yaml.safe_dump({'title': title, 'floors': []}))
    paths.LEARNED.write_text(f'- {lesson}\\n')
    kept.write_text(f'title: {title}\\n')
    gitrepo.commit(title, 'person')
save('Before', 'Keep the garage door first')
then = gitrepo.log(1)[0]['sha']
save('After', 'Never hide the coffee machine')
assert gitrepo.restore(then)[0]
assert 'Before' in paths.DASHBOARD.read_text()
assert 'coffee machine' in paths.LEARNED.read_text()
assert kept.read_text() == 'title: After\\n'
""",
}


@pytest.fixture(scope="module")
def went_wrong(tmp_path_factory) -> dict:
    tmp_path = tmp_path_factory.mktemp("morph")
    (tmp_path / ".brain").mkdir()
    (tmp_path / ".brain" / "features.json").write_text('{"morph": true, "learning_loop": true}')
    env = {**os.environ, "PYTHONPATH": str(REPO / "brain" / "morph" / "service"), "PYTHONDONTWRITEBYTECODE": "1",
           "MORPH_DIR": str(tmp_path / "morph"), "MORPH_SHARED": str(tmp_path / ".morph"),
           "MORPH_DATA": str(tmp_path / "data"), "MORPH_BRAIN_SHARED": str(tmp_path / ".brain"),
           "MORPH_SHIPPED": str(REPO / "brain" / "custom_components" / "brain" / "morph" / "frontend"),
           "MORPH_BRAIN_UID": str(os.geteuid())}
    run = subprocess.run([sys.executable, "-c", RUN], input=json.dumps(STORIES),
                         env=env, capture_output=True, text=True, timeout=30)
    assert run.returncode == 0, run.stderr[-2000:]
    return json.loads(run.stdout.splitlines()[-1])


@pytest.mark.parametrize("story", STORIES)
def test_nothing_of_the_households_is_lost(story, went_wrong):
    assert story not in went_wrong, went_wrong[story]
