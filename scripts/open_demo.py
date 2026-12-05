"""Open the shipped 50+20 example for today in a dedicated demonstration ledger."""
from datetime import date
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core import pipeline, storage


def main():
    today = date.today().isoformat()
    store = storage.JsonStore(ROOT / 'raccoon-demo.json')
    if store.get_day(today):
        return
    day = json.loads((ROOT / 'docs/samples/after.json').read_text(encoding='utf-8'))
    day.update(date=today, want_prescription=False, prescription={},
               raw_text='我好像在 B 站刷了 70 分钟。')
    day['chat'][0]['text'] = day['raw_text']
    day = pipeline.mark_weight(day, 'f1a', 'heavy', '这节课拖了一周才打开')
    day = pipeline.save_carry_note(day, '报告的图画好了，明天给横轴补上单位。')
    store.save_day(day)


if __name__ == '__main__':
    main()
