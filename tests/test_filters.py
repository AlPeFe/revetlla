"""Tests de fechas, ámbito geográfico y filtros (sin red)."""

from __future__ import annotations

import unittest
from datetime import date

from eventero.filters import (
    ANDORRA,
    CATALONIA,
    apply_filters,
    detect_region,
    parse_date,
    region_for,
    resolve_range,
    split_scopes,
    text_matches,
)
from eventero.models import Event


class TestParseDate(unittest.TestCase):
    def test_iso_and_european(self):
        self.assertEqual(parse_date("2026-11-07"), date(2026, 11, 7))
        self.assertEqual(parse_date("07/11/2026"), date(2026, 11, 7))
        self.assertEqual(parse_date("07/11/26"), date(2026, 11, 7))
        self.assertIsNone(parse_date("no es una fecha"))
        self.assertIsNone(parse_date(""))

    def test_relative_expressions(self):
        today = date.today()
        self.assertEqual(parse_date("hoy"), today)
        self.assertEqual(parse_date("avui"), today)


class TestResolveRange(unittest.TestCase):
    def test_defaults_to_week(self):
        dfrom, dto = resolve_range(None, None)
        self.assertEqual(dfrom, date.today())
        self.assertEqual((dto - dfrom).days, 6)

    def test_days_and_swap(self):
        dfrom, dto = resolve_range("2026-11-10", None, days=3)
        self.assertEqual((dfrom, dto), (date(2026, 11, 10), date(2026, 11, 12)))
        dfrom, dto = resolve_range("2026-11-10", "2026-11-01")
        self.assertEqual((dfrom, dto), (date(2026, 11, 1), date(2026, 11, 10)))


class TestRegion(unittest.TestCase):
    def test_andorra_parishes(self):
        self.assertEqual(detect_region("la Massana"), ANDORRA)
        self.assertEqual(detect_region("Andorra la Vella"), ANDORRA)
        self.assertEqual(detect_region("Escaldes-Engordany"), ANDORRA)

    def test_catalan_municipalities(self):
        self.assertEqual(detect_region("Girona"), CATALONIA)
        self.assertEqual(detect_region("Sant Feliu Sasserra"), CATALONIA)

    def test_out_of_scope_is_dropped(self):
        for city in ["Madrid", "Lleó", "Palma", "París", "Ceret", "Valencia"]:
            self.assertEqual(region_for(city), "out-of-scope", city)

    def test_missing_city_defaults_to_catalonia(self):
        self.assertEqual(region_for(None), CATALONIA)

    def test_split_scopes(self):
        self.assertEqual(split_scopes("catalunya"), [CATALONIA])
        self.assertEqual(split_scopes("andorra"), [ANDORRA])
        self.assertEqual(split_scopes("all"), [CATALONIA, ANDORRA])
        self.assertEqual(split_scopes(None), [CATALONIA, ANDORRA])


class TestApplyFilters(unittest.TestCase):
    def _ev(self, **kw):
        base = dict(
            title="Fira de Tardor",
            url="https://example.test/e1",
            source="test",
            source_name="Test",
            source_url="https://example.test",
            start=date(2026, 11, 3),
            end=date(2026, 11, 3),
            city="Girona",
            region=CATALONIA,
        )
        base.update(kw)
        return Event(**base)

    def test_overlap_and_scope(self):
        evs = [
            self._ev(),
            self._ev(title="Otro", start=date(2026, 12, 1), end=date(2026, 12, 1)),
            self._ev(title="Madrid", city="Madrid", region="out-of-scope"),
        ]
        out = apply_filters(evs, date(2026, 11, 1), date(2026, 11, 7))
        self.assertEqual([e.title for e in out], ["Fira de Tardor"])

    def test_where_filter_accent_insensitive(self):
        evs = [self._ev(city="Berga"), self._ev(title="X", city="Girona", url="u2")]
        out = apply_filters(evs, date(2026, 11, 1), date(2026, 11, 7), where="girona")
        self.assertEqual(len(out), 1)
        self.assertTrue(text_matches(evs[0], "berga"))

    def test_free_only(self):
        evs = [
            self._ev(price="Gratis"),
            self._ev(title="Pago", price="12 €", url="u2"),
        ]
        out = apply_filters(evs, date(2026, 11, 1), date(2026, 11, 7), free_only=True)
        self.assertEqual([e.title for e in out], ["Fira de Tardor"])


if __name__ == "__main__":
    unittest.main()
