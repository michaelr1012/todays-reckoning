"""小浣熊值夜班场景（场景层移植自队友的 frontend_preview.py）。

只搬画面和动效：进度、数据、按钮全部由外部传参，这一层不碰业务。
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

_ART = Path(__file__).resolve().parents[1] / "raccoon_images"

SCENE_CSS = """
    * { margin: 0; padding: 0; box-sizing: border-box; }
    html, body {
        width: 100%; height: 100%;
        background: #0f1226;
        font-family: "Microsoft YaHei", sans-serif;
        overflow: hidden;
    }
    .scene {
        position: relative;
        width: 100%; height: 100%;
        background: linear-gradient(180deg, #171a36 0%, #232748 60%, #2c3057 100%);
        overflow: hidden;
    }
    .scene.lit {
        background: linear-gradient(180deg, #232a55 0%, #333a6b 60%, #3d4479 100%);
    }

    /* ---- 星星 ---- */
    .star {
        position: absolute; width: 2px; height: 2px;
        background: #fff; border-radius: 50%;
        animation: twinkle 3s infinite cubic-bezier(0.4, 0.0, 0.2, 1);
    }
    @keyframes twinkle {
        0%, 100% { opacity: .25; transform: scale(.8); }
        50%      { opacity: 1;   transform: scale(1.3); }
    }

    /* ---- 月亮 ---- */
    .moon {
        position: absolute; top: 26px; right: 48px;
        width: 58px; height: 58px; border-radius: 50%;
        background: #ffeaa7;
        box-shadow: 0 0 34px rgba(255,234,167,.55);
        animation: moonGlow 5s ease-in-out infinite;
    }
    @keyframes moonGlow {
        0%, 100% { box-shadow: 0 0 26px rgba(255,234,167,.45); }
        50%      { box-shadow: 0 0 52px rgba(255,234,167,.85); }
    }

    /* ---- 台灯 ---- */
    .lamp { position: absolute; left: 50%; top: 72px; transform: translateX(-50%); }
    .shade {
        width: 96px; height: 44px; margin: 0 auto;
        background: #7a6248; border-radius: 48px 48px 6px 6px;
        box-shadow: inset 0 -6px 10px rgba(0,0,0,.25);
    }
    .bulb {
        width: 22px; height: 22px; margin: -8px auto 0;
        border-radius: 50%; background: #565663;
        transition: all .6s ease-out;
    }
    .bulb.on {
        background: #ffe27a;
        box-shadow: 0 0 26px rgba(255,226,122,.9);
        animation: bulbGlow 2.4s ease-in-out infinite;
    }
    @keyframes bulbGlow {
        0%, 100% { box-shadow: 0 0 18px rgba(255,226,122,.65); }
        50%      { box-shadow: 0 0 38px rgba(255,226,122,1); }
    }
    .pole { width: 7px; height: 112px; margin: 0 auto; background: #5d4e37; border-radius: 4px; }
    .base { width: 74px; height: 10px; margin: 0 auto; background: #5d4e37; border-radius: 5px; }
    .lightcone {
        position: absolute; top: 118px; left: 50%; transform: translateX(-50%);
        width: 340px; height: 200px;
        background: linear-gradient(180deg, rgba(255,224,148,.34) 0%, rgba(255,224,148,0) 100%);
        clip-path: polygon(37% 0, 63% 0, 100% 100%, 0 100%);
        opacity: 0; transition: opacity .7s ease-out;
        pointer-events: none;
    }
    .lightcone.on {
        opacity: 1;
        animation: conePulse 3s ease-in-out infinite;
    }
    @keyframes conePulse {
        0%, 100% { opacity: .72; }
        50%      { opacity: 1; }
    }

    /* ---- 桌子 ---- */
    .desk {
        position: absolute; bottom: 0; left: 0; width: 100%; height: 168px;
        background: linear-gradient(180deg, #6d5d4b 0%, #55462f 100%);
        border-top: 6px solid #7d6a52;
    }

    /* ---- 小浣熊 ---- */
    .raccoon {
        position: absolute; bottom: 92px; left: 50%;
        transform: translateX(-50%);
        animation: breathe 3.4s ease-in-out infinite;
    }
    @keyframes breathe {
        0%, 100% { transform: translateX(-50%) translateY(0); }
        50%      { transform: translateX(-50%) translateY(-7px); }
    }
    .body {
        width: 92px; height: 104px; background: #8b7d6b;
        border-radius: 46% 46% 44% 44%;
        position: relative;
    }
    .head {
        width: 82px; height: 74px; background: #8b7d6b;
        border-radius: 50%; position: absolute; top: -46px; left: 5px;
    }
    .ear {
        width: 24px; height: 28px; background: #6d5d4b;
        border-radius: 50% 50% 40% 40%; position: absolute; top: -4px;
    }
    .ear.l { left: 12px; transform: rotate(-12deg); }
    .ear.r { right: 12px; transform: rotate(12deg); }
    .ear-in {
        width: 12px; height: 15px; background: #c9a49b;
        border-radius: 50%; position: absolute; top: 7px; left: 6px;
    }
    .mask {
        position: absolute; top: 26px; left: 8px;
        width: 66px; height: 27px; background: #3a3a42;
        border-radius: 46%;
    }
    .eye {
        width: 15px; height: 15px; background: #fff;
        border-radius: 50%; position: absolute; top: 30px;
        overflow: hidden;
    }
    .eye.l { left: 21px; }
    .eye.r { right: 21px; }
    .pupil {
        width: 8px; height: 8px; background: #16161c;
        border-radius: 50%; position: absolute; top: 4px; left: 4px;
        animation: blink 5s infinite;
    }
    .glint {
        width: 2.5px; height: 2.5px; background: #fff;
        border-radius: 50%; position: absolute; top: 5px; left: 5px; opacity: .95;
    }
    @keyframes blink {
        0%, 94%, 100% { transform: scaleY(1); }
        96%           { transform: scaleY(.08); }
    }
    .snout {
        width: 30px; height: 24px; background: #cbbba6;
        border-radius: 50%; position: absolute; top: 42px; left: 26px;
    }
    .nose {
        width: 10px; height: 8px; background: #2b2b32;
        border-radius: 50%; position: absolute; top: 42px; left: 36px;
    }
    .mouth {
        width: 12px; height: 6px; border-bottom: 2px solid #6b5c4c;
        border-radius: 0 0 12px 12px; position: absolute; top: 54px; left: 35px;
    }
    .tail {
        position: absolute; right: -22px; bottom: 22px;
        width: 58px; height: 21px; background: #8b7d6b;
        border-radius: 14px; transform: rotate(26deg);
    }
    .stripe-a, .stripe-b {
        position: absolute; top: 0; height: 22px; width: 12px;
        background: #3a3a42; border-radius: 8px;
    }
    .stripe-a { left: 20px; }
    .stripe-b { left: 40px; }

    /* ---- 账本 ---- */
    .book {
        position: absolute; bottom: 116px; left: 63%;
        width: 76px; height: 54px; background: #a97c50;
        border-radius: 5px; transform: rotate(-6deg);
        box-shadow: 3px 4px 10px rgba(0,0,0,.35);
        transition: width .6s ease-out .2s, background .6s ease-out .2s;
        overflow: hidden;
    }
    .book.open { width: 128px; background: #f4e4c1; }
    .book .spine {
        position: absolute; left: 0; top: 0; width: 12px; height: 100%;
        background: #8a5f38;
    }
    .book .line {
        height: 2px; background: #b09b7c; margin: 8px 12px 8px 22px;
        opacity: 0; transition: opacity .6s ease-out .2s;
    }
    .book.open .line { opacity: .75; }

    /* ---- 铅笔 ---- */
    .pencil {
        position: absolute; bottom: 120px; right: 21%;
        width: 76px; height: 11px; border-radius: 6px;
        background: linear-gradient(180deg, #ffd257 0%, #e8a72c 100%);
        transform: rotate(-28deg);
        box-shadow: 2px 3px 6px rgba(0,0,0,.3);
    }
    .pencil .tip {
        position: absolute; right: -12px; top: 0;
        width: 0; height: 0;
        border-left: 13px solid #d9c39b;
        border-top: 5.5px solid transparent;
        border-bottom: 5.5px solid transparent;
    }
    .pencil .lead {
        position: absolute; right: -12px; top: 3px;
        width: 0; height: 0;
        border-left: 5px solid #2b2b32;
        border-top: 2.5px solid transparent;
        border-bottom: 2.5px solid transparent;
    }
    .pencil .band {
        position: absolute; left: -10px; top: 0; width: 12px; height: 11px;
        background: #e06b5c; border-radius: 6px 0 0 6px;
    }

    /* ---- 咖啡 ---- */
    .cup {
        position: absolute; bottom: 118px; left: 12%;
        width: 50px; height: 56px; background: #7d4b32;
        border-radius: 5px 5px 14px 14px;
        box-shadow: 2px 4px 9px rgba(0,0,0,.32);
    }
    .cup .coffee {
        position: absolute; top: 4px; left: 5px; width: 40px; height: 10px;
        background: #4a2a1c; border-radius: 50%;
    }
    .cup .handle {
        position: absolute; right: -20px; top: 16px;
        width: 26px; height: 30px;
        border: 6px solid #7d4b32; border-left: none;
        border-radius: 0 50% 50% 0;
    }
    .steam-group {
        position: absolute; bottom: 100%; left: 0; width: 100%;
        display: flex; justify-content: center; gap: 8px;
    }
    .steam {
        width: 5px; height: 22px;
        background: rgba(255,255,255,.34); border-radius: 50%;
        animation: rise 2.6s ease-in-out infinite;
    }
    .steam.s2 { animation-delay: .8s; }
    .steam.s3 { animation-delay: 1.6s; }
    @keyframes rise {
        0%   { transform: translateY(0) scaleX(1);    opacity: 0; }
        25%  { opacity: .55; }
        100% { transform: translateY(-30px) scaleX(1.9); opacity: 0; }
    }

    /* ---- 招牌 ---- */
    .sign {
        position: absolute; top: 23%; left: 19%;
        transform: translate(-50%,-50%);
        background: linear-gradient(180deg, #f7e9c9 0%, #e8d2a6 100%);
        padding: 16px 30px; border-radius: 12px;
        border: 3px solid #8b7355;
        box-shadow: 0 12px 22px rgba(0,0,0,.45);
        color: #3b2f2f; text-align: center; font-weight: bold;
        opacity: 0; transition: opacity .9s ease;
        animation: swing 3.6s ease-in-out infinite;
    }
    .sign.show { opacity: 1; }
    .sign .big { font-size: 22px; letter-spacing: 2px; }
    .sign .small {
        font-size: 12px; margin-top: 5px; color: #7a6248; letter-spacing: 3px;
    }
    @keyframes swing {
        0%, 100% { transform: translate(-50%,-50%) rotate(-2deg); }
        50%      { transform: translate(-50%,-50%) rotate(2deg); }
    }

    /* ---- 底部字幕 ---- */
    .caption {
        position: absolute; bottom: 14px; left: 0; width: 100%;
        text-align: center; font-size: 13px; letter-spacing: 1px;
        color: rgba(255,255,255,.72);
    }
    .fadein { animation: fadeIn 1.4s ease both; }
    @keyframes fadeIn {
        from { opacity: 0; transform: translateY(8px); }
        to   { opacity: 1; transform: translateY(0); }
    }
"""


def draw_scene(lit: bool, show_sign: bool = False, raccoon_image: str = "wave") -> None:
    """把小浣熊值夜班场景画出来。

    用 st.iframe 把场景画在 iframe 里：
    这样 HTML/CSS 一定被浏览器渲染，不会被 Streamlit 当成文字显示出来。
    
    raccoon_image: 小浣熊图片类型
      - "wave": 招手（未开灯）
      - "happy": 开心指向（开灯后提问）
      - "confused": 疑惑（擦账时）
      - "shy": 害羞/满足（盖章后）
    """
    import random
    import base64
    from pathlib import Path

    random.seed(42)  # 固定随机种子，星星位置每次一样
    stars = "".join(
        f'<div class="star" style="left:{random.randint(2, 97)}%;'
        f' top:{random.randint(2, 62)}%;'
        f' animation-delay:{random.uniform(0, 3):.2f}s;"></div>'
        for _ in range(34)
    )

    # 加载小浣熊图片并转成 base64
    image_map = {
        "wave": "raccoon_wave.png",
        "happy": "raccoon_happy.png",
        "confused": "raccoon_confused.png",
        "shy": "raccoon_shy.png",
    }
    image_file = _ART / image_map.get(raccoon_image, "raccoon_wave.png")
    
    raccoon_b64 = ""
    if image_file.exists():
        with open(image_file, "rb") as f:
            raccoon_b64 = base64.b64encode(f.read()).decode()

    lit_class = " lit" if lit else ""
    bulb_class = " on" if lit else ""
    cone_class = " on" if lit else ""
    book_class = " open" if lit else ""
    sign_class = " show" if show_sign else ""
    caption = (
        "台灯亮了，账本摊开，今晚的夜班开始了"
        if lit
        else "夜深了，小浣熊坐在桌边，等你把灯点亮…"
    )

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<style>{SCENE_CSS}</style>
</head>
<body>
  <div class="scene{lit_class}">

    {stars}

    <div class="moon"></div>

    <div class="lightcone{cone_class}"></div>
    <div class="lamp">
      <div class="shade"></div>
      <div class="bulb{bulb_class}"></div>
      <div class="pole"></div>
      <div class="base"></div>
    </div>

    <div class="desk"></div>

    <div class="raccoon">
      <img src="data:image/png;base64,{raccoon_b64}" 
           alt="小浣熊" 
           style="width: 180px; height: 180px; display: block;">
    </div>

    <div class="book{book_class}">
      <div class="spine"></div>
      <div class="line"></div>
      <div class="line"></div>
      <div class="line"></div>
      <div class="line"></div>
    </div>

    <div class="pencil">
      <div class="band"></div>
      <div class="tip"></div>
      <div class="lead"></div>
    </div>

    <div class="cup">
      <div class="coffee"></div>
      <div class="handle"></div>
      <div class="steam-group">
        <div class="steam"></div>
        <div class="steam s2"></div>
        <div class="steam s3"></div>
      </div>
    </div>

    <div class="sign{sign_class}">
      <div class="big">今日对账</div>
      <div class="small">营业中</div>
    </div>

    <div class="caption fadein">{caption}</div>
  </div>
</body>
</html>"""

    st.iframe(html, height=430)
