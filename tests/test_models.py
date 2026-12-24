from datetime import datetime

from xmlsearch_api import BatchItem, decode_batch, decode_search
from xmlsearch_api.errors import DecodeError, json_error, xml_error

import pytest


def test_unknown_fields_are_kept_and_serialised_back():
    serp = decode_search([{"word": "q", "brand_new": [1, 2]}])
    assert serp.word == "q"
    assert serp.model_extra == {"brand_new": [1, 2]}
    assert serp.model_dump()["brand_new"] == [1, 2]
    assert serp.results == [] and serp.ads == [] and serp.categories == []
    assert serp.ai_answer is None and serp.ai_meta is None and serp.misspell is None
    assert serp.position == 0


def test_strings_are_coerced_to_numbers_and_flags():
    serp = decode_search(
        [
            {
                "word": "q",
                "results_count": "9",
                "results": [{"pos": "3", "serp_pos": 11, "is_verified": "false", "pubdate_date": "2026-09-15T15:41:00+03:00"}],
            }
        ]
    )
    assert serp.results_count == 9
    assert serp.results[0].pos == 3
    assert serp.results[0].is_verified is False
    assert serp.results[0].pubdate_date == datetime.fromisoformat("2026-09-15T15:41:00+03:00")


def test_decode_batch_marks_failed_items():
    items = decode_batch([{"word": "a", "results": []}, {"word": "b", "error_code": "500", "error": "fail"}, {"error_code": 100}])
    assert items[0].ok and items[0].response.word == "a"
    assert not items[1].ok and items[1].response is None
    assert items[1].error.code() == 500 and items[1].error.message == "fail"
    assert items[2].query is None and items[2].error.code() == 100
    assert isinstance(items[0], BatchItem)


def test_decode_search_rejects_empty_and_invalid():
    with pytest.raises(DecodeError):
        decode_search([])
    with pytest.raises(DecodeError):
        decode_search([{"results": "not-a-list", "word": "q"}])
    with pytest.raises(DecodeError):
        decode_search([{"results": [{"sitelinks": [{"title": 5}]}]}])


def test_json_error_picks_the_message_key():
    assert json_error({"error_code": 1, "message": "m"}).message == "m"
    assert json_error({"error_code": 1, "error": "e", "message": "m"}).message == "e"
    assert json_error({"error_code": "x"}).code() is None
    assert json_error({"error_code": 2}).message == ""


def test_xml_error_parser():
    assert xml_error("<ok/>") is None
    assert xml_error("<errors>not an error tag</errors>") is None
    assert xml_error('<error code="15"></error>').message == ""
    assert xml_error('<error code="15"/>').message == ""
    assert xml_error('<error code="15"></error>').code() == xml_error('<error code="15"/>').code() == 15
    parsed = xml_error('<yandexsearch><response><error code="500">A &lt;b&gt;tag&lt;/b&gt; &amp; more</error>')
    assert parsed.code() == 500
    assert parsed.message == "A <b>tag</b> & more"
    assert xml_error("<error>no code</error>").code() is None
