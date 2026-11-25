"""Every user-facing core message must have an English rendering (English is the primary UI language)."""
import pytest

from core.messages import to_en
from core.pipeline import DATA_RAW, InputError, reconcile
from tests.audit.mutations import MUTATIONS

needs_data = pytest.mark.skipif(not (DATA_RAW / "recibos_cobrados_2026-10.csv").exists(), reason="no data")


@needs_data
@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_all_mutation_messages_translate(name):
    stm, rec = MUTATIONS[name]()
    try:
        msgs = reconcile(stm, rec).warnings
    except InputError as e:
        msgs = [str(e)]
    for m in msgs:
        assert to_en(m) != m, f"untranslated: {m}"


def test_unknown_message_passthrough():
    assert to_en("something new") == "something new"
