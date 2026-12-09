from pathlib import Path

import pytest

from powerdata import agent, pipeline
from powerdata.config import load_config

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def wh(tmp_path_factory):
    wh = tmp_path_factory.mktemp("wh")
    pipeline.run([ROOT / "data" / "samples" / "nldc_psp", ROOT / "data" / "samples" / "nrldc_psp"], wh, load_config())
    return wh


def test_point_question_returns_value_with_caveats(wh):
    text = agent.answer("What was the shortfall in Punjab on 3 Dec?", wh, load_config())
    assert "3.82 MU" in text and "Caveats:" in text and "provisional" in text


def test_out_of_scope_state_is_refused_not_guessed(wh):
    text = agent.answer("Shortfall in Maharashtra on 3 Dec", wh, load_config())
    assert text.startswith("Out of scope")


def test_out_of_scope_date_is_refused(wh):
    assert agent.answer("shortfall in punjab on 15 dec", wh, load_config()).startswith("Out of scope")


def test_ranking_question(wh):
    text = agent.answer("Which state had the highest shortage?", wh, load_config())
    assert text.splitlines()[1].startswith("1. Punjab")
