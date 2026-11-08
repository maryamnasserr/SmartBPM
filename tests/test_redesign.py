"""User journeys added by the five-page redesign."""
from pathlib import Path
import pandas as pd
from streamlit.testing.v1 import AppTest
from smartbpm.dashboard import C
from smartbpm.ui_case import case_history
ROOT = Path(__file__).resolve().parents[1]


def test_case_history_preserves_ties_and_repetitions():
    frame = pd.DataFrame({C.case:['a','b','a','a'], C.activity:['submit','other','submit','pay'], C.timestamp:pd.to_datetime(['2020-01-01T00:00:00Z','2020-01-01T00:00:00Z','2020-01-01T00:00:00Z','2020-01-03T00:00:00Z']), '_source_order':[0,1,2,3]})
    history = case_history(frame,'a')
    assert history[C.activity].tolist()==['submit','submit','pay']
    gaps = history['Gap since preceding event (days)']
    assert pd.isna(gaps.iloc[0]) and gaps.iloc[1:].tolist()==[0.,2.]


def test_five_pages_and_real_case_search():
    app = AppTest.from_file(str(ROOT/'app.py'), default_timeout=90).run()
    pages = ['Overview','Process Discovery','Performance & Machine Learning','AI Recommendations','Simulation & Comparison']
    assert app.sidebar.radio[0].options == pages
    for page in pages:
        app.sidebar.radio[0].set_value(page).run()
        assert not app.exception, page
    app.sidebar.radio[0].set_value('Process Discovery').run()
    app.sidebar.radio[1].set_value('Case explorer').run()
    app.text_input(key='case_search').set_value('declaration 108210').run()
    assert not app.exception
    assert app.selectbox[0].value=='declaration 108210'
    assert any(m.value=='18' for m in app.metric)
    app.text_input(key='case_search').set_value('no-such-declaration-xyz').run()
    assert not app.exception
    assert any('No declaration matches' in x.value for x in app.info)
    next(b for b in app.button if b.label=='Clear search').click().run()
    assert app.text_input(key='case_search').value==''
