"""The night desk and paper surfaces shared by the production home screen."""
from __future__ import annotations

import base64
from functools import lru_cache
from io import BytesIO
from pathlib import Path

import streamlit as st
from PIL import Image

_ART = Path(__file__).resolve().parents[1] / 'raccoon_images'

# 合并预览版时丢掉的动效：预览版的小浣熊是纯 CSS 画的，会呼吸、会眨眼；
# 换成 AI 生成图之后整个场景变成静态 HTML。这里把动效加回来——
# 图保留（眨眼做不到，图是静态的），呼吸、星光、月亮、台灯都动。
_MOTION_CSS = '''
@media (prefers-reduced-motion: no-preference) {
  @keyframes rc-breathe {
    0%, 100% { transform: translateX(-25%) translateY(0) scale(1); }
    50%      { transform: translateX(-25%) translateY(-7px) scale(1.015); }
  }
  @keyframes rc-twinkle {
    0%, 100% { opacity: .45; }
    50%      { opacity: 1; }
  }
  @keyframes rc-moon {
    0%, 100% { box-shadow: 0 0 16px #ffeaa755; }
    50%      { box-shadow: 0 0 34px #ffeaa7bb; }
  }
  @keyframes rc-lamp {
    0%, 100% { box-shadow: 0 9px 18px #ffe0a166; }
    50%      { box-shadow: 0 9px 34px #ffe0a1cc; }
  }
  .night-desk .portrait {
    animation: rc-breathe 3.6s ease-in-out infinite;
    transform-origin: bottom center;
    will-change: transform;
  }
  .night-desk .stars   { animation: rc-twinkle 4.2s ease-in-out infinite; }
  .night-desk .moon    { animation: rc-moon 5s ease-in-out infinite; }
  .night-desk.lit .lamp::before { animation: rc-lamp 2.8s ease-in-out infinite; }
}
'''


@lru_cache(maxsize=4)
def _portrait(mood: str) -> str:
    with Image.open(_ART / f'raccoon_{mood}.png') as original:
        portrait = original.convert('RGBA')
        portrait.thumbnail((450, 450), Image.Resampling.LANCZOS)
        stream = BytesIO()
        portrait.save(stream, format='WEBP', quality=87)
    return base64.b64encode(stream.getvalue()).decode('ascii')


@lru_cache(maxsize=1)
def _paw_uri() -> str:
    """票角上的爪印（小图，直接用 PNG，不转格式）。"""
    with Image.open(_ART / 'paw.png') as original:
        paw = original.convert('RGBA')
        paw.thumbnail((120, 120), Image.Resampling.LANCZOS)
        stream = BytesIO()
        paw.save(stream, format='PNG')
    return base64.b64encode(stream.getvalue()).decode('ascii')


def paw_mark() -> None:
    """小浣熊按住票角：印在今日小票左下角。"""
    st.html(
        f'<img class="paw-corner" src="data:image/png;base64,{_paw_uri()}" '
        'alt="小浣熊的爪印按在小票左下角">'
    )


def paw_image(width: int = 36) -> None:
    """小爪印小图，用来放在标题前（不遮挡正文）。"""
    st.image(str(_ART / 'paw.png'), width=width)


def theme() -> None:
    st.html(f'<style>{_MOTION_CSS}</style>')
    st.html('''<style>
    .night-desk {position:relative;isolation:isolate;overflow:hidden;border-radius:18px;height:clamp(165px,22vw,238px);background:linear-gradient(#171a36,#2c3057 75%);color:#ffebbf;display:flex;align-items:flex-start;padding:clamp(15px,3vw,32px);font-family:"Microsoft YaHei",sans-serif;box-sizing:border-box}
    .night-desk.lit {background:linear-gradient(#232a55,#3d4479 75%)}
    .night-desk::before {content:"";position:absolute;bottom:0;left:0;right:0;height:30%;background:linear-gradient(#78664c,#55462f);border-top:4px solid #8e7856;z-index:-1}
    .night-desk .moon {position:absolute;right:7%;top:10%;width:clamp(25px,6vw,44px);aspect-ratio:1;background:#ffeaa7;border-radius:100%;box-shadow:0 0 25px #ffeaa775}
    .night-desk .lamp {position:absolute;left:62%;bottom:26%;width:5px;height:43%;background:#977953}
    .night-desk .lamp::before {content:"";position:absolute;top:0;left:-27px;width:60px;height:27px;background:#98764e;border-radius:42px 42px 5px 5px}
    .night-desk.lit .lamp::before {background:#e4ad59;box-shadow:0 11px 25px #ffe0a185}
    .night-desk .portrait {position:absolute;width:clamp(120px,24vw,190px);height:86%;bottom:1%;left:40%;transform:translateX(-25%);object-fit:contain;z-index:1}
    .night-desk .shop {font-size:clamp(20px,4vw,33px);font-weight:700;letter-spacing:.06em}
    .night-desk .sign {margin-top:6px;color:#ead8b6;font-size:14px}
    .night-desk .stars {position:absolute;inset:0;z-index:-1;background-image:radial-gradient(1px 1px at 24% 18%,#fff 90%,transparent),radial-gradient(1px 1px at 68% 10%,#fff 90%,transparent),radial-gradient(1px 1px at 12% 52%,#fff 90%,transparent),radial-gradient(1px 1px at 80% 45%,#fff 90%,transparent);background-size:46% 73%}
    .st-key-night_receipt {position:relative;background:#fff8e6;color:#382d24;border:1px solid #d7bc87;border-radius:5px 17px 5px 5px;padding:clamp(14px,3vw,28px);box-shadow:1px 5px 12px #5b49201a;overflow-wrap:anywhere}
    .st-key-night_receipt .paw-corner {position:absolute;left:12px;bottom:10px;width:clamp(38px,7vw,58px);opacity:.9;transform:rotate(-12deg);filter:drop-shadow(0 1px 2px #5b492033);pointer-events:none}
    .st-key-night_receipt .stamp-note {margin-left:1.6em;font-size:.85em;color:#8a7457;line-height:1.5}
    .stepper {display:flex;gap:6px;margin:2px 0 12px}
    .stepper .step {flex:1;text-align:center;font-size:12px;padding:6px 4px;border-radius:999px;background:#efe9dd;color:#8a7457;border:1px solid #e3ded2;white-space:nowrap}
    .stepper .step.active {background:#3b6e5a;color:#fff;border-color:#3b6e5a;font-weight:600}
    .stepper .step.done {background:#dfe9e3;color:#3b6e5a;border-color:#cfdcd5}
    .st-key-night_receipt:before {content:"";display:block;border-top:2px dashed #d7bc87;margin-bottom:5px}
    .st-key-night_receipt [data-testid="stText"] {white-space:pre-wrap;overflow-wrap:anywhere;color:#382d24}
    .st-key-night_receipt h3,.st-key-night_receipt p,.st-key-night_receipt [data-testid="stCaptionContainer"] {color:#493b2a}
    @media(max-width:600px){.night-desk .portrait{left:45%}.st-key-night_receipt{padding:12px}.st-key-ticket_controls button {min-height:44px}}
    </style>''')


def desk(mood: str, *, lit: bool = True) -> None:
    moods = {'wave': '招手', 'happy': '摊开账本', 'confused': '核对细节', 'shy': '收好账本'}
    if mood not in moods:
        mood = 'wave'
    label = '营业中' if lit else '等你点灯'
    st.html(f'''<div class="night-desk {'lit' if lit else ''}"><div class="stars"></div><div class="moon"></div>
    <div><div class="shop">浣熊账房</div><div class="sign">夜班 · {label}</div></div><div class="lamp"></div>
    <img class="portrait" src="data:image/webp;base64,{_portrait(mood)}" alt="值夜班的小浣熊在{moods[mood]}"></div>''')
