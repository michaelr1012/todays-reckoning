"""词库测试：状态/人设分离、安全阀词表、滑条选项、例句完整性。"""

from __future__ import annotations

import pytest

from core import tones


def test_all_profiles_have_persona_and_examples():
    for level in tones.level_options():
        profile = tones.tone(level)
        assert profile["persona"].strip()
        assert len(profile["examples"]) >= 4
        assert profile["max_minutes"] >= 10


def test_format_level_shows_state_not_persona():
    """滑条只显示"今天怎么样"，绝不显示"用什么语气"——这是那次误解的根因。"""
    assert tones.format_level(1) == "1 超能打"
    assert tones.format_level(3) == "3 一般般"
    assert tones.format_level(5) == "5 彻底摆烂"

    for level in tones.level_options():
        assert tones.tone(level)["name"] not in tones.format_level(level)


def test_state_and_persona_are_separate():
    assert tones.state(5) == "彻底摆烂"
    assert tones.name(5) == "毒舌自嘲"
    assert tones.state(1) == "超能打"
    assert tones.name(1) == "痛快庆祝"


def test_feel_picker_allows_no_rating():
    """默认可以是「说不好」：不逼一个觉得自己啥也没干的人先给自己贴标签。"""
    assert tones.FEEL_UNSET == 0
    assert tones.FEEL_UNSET in tones.feel_options()
    assert tones.format_feel(tones.FEEL_UNSET) == "说不好"
    assert tones.format_feel(3) == "3 一般般"


@pytest.mark.parametrize(
    "text",
    [
        "今天特别崩溃，什么都没做成",
        "学不进去，一直在自责",
        "有点想哭，撑不住了",
    ],
)
def test_low_mood_detected(text):
    assert tones.detect_low_mood(text)


def test_tired_but_fine_is_not_low_mood():
    # "累" 本身不算情绪崩溃，否则天天都在安抚
    assert not tones.detect_low_mood("今天好累但把事情做完了")


def test_label_for_key():
    assert tones.label_for_key("safety") == "温柔安抚"
    assert tones.label_for_key("level_2") == "温柔肯定"
    assert tones.label_for_key(None, level=4) == "轻度调侃"


def test_examples_block_is_prompt_ready():
    block = tones.format_examples(tones.tone(2))
    assert block.count("- ") == 4
    assert "点头" not in block  # 只放例句，不把语气说明混进去


def test_tone_returns_a_copy():
    profile = tones.tone(2)
    profile["name"] = "被改了"
    assert tones.tone(2)["name"] == "温柔肯定"
