"""Tests de los parsers de cada fuente con fragmentos reales (sin red)."""

from __future__ import annotations

import base64
import json
import unittest
from datetime import date

from eventero.models import merge_duplicates, sanitize_dates
from eventero.sources.femturisme import parse_spanish_range
from eventero.sources.festacatalunya import FestaCatalunyaSource
from eventero.sources.gencat import GencatSource
from eventero.sources.mercadillos import _parse_entries
from eventero.sources.catalunya_com import CatalunyaComSource


FEM_CARDS = """
<a href="https://femturisme.cat/es/agenda/castanada-en-la-massana" class="ft-card gtm-click"
   data-el-id="8523" data-el-type="agenda" title="Casta&ntilde;ada en la Massana">
  <div class="ft-card__media"></div>
  <div class="ft-card__body">
    <h3 class="ft-card__title">Casta&ntilde;ada en la Massana</h3>
    <span class="ft-card__loc">28 de octubre …</span>
  </div>
</a>
<a href="https://femturisme.cat/es/agenda/fiesta-major-del-30-de-octubre-de-salou" class="ft-card"
   data-el-id="8530" title="Fiesta Mayor de Salou">
  <span class="ft-card__loc">Del 25 al 30 de octubre</span>
</a>
"""

FESTA_HTML = """
<a href="https://www.festacatalunya.cat/festes/festes-festes-gastronomiques/vitis-aiguamurcia"
   class="bg-white rounded-2xl overflow-hidden shadow-lg group event-card" data-event-id="17">
  <h3 class="text-lg font-bold"> VITIS Aiguam&uacute;rcia </h3>
  <span class="flex items-center bg-red-600"> 30/10/2026 - 01/11/2026 </span>
  <!-- Municipality -->
  <p class="text-gray-600 text-sm mb-1"> Aiguam&uacute;rcia </p>
</a>
<a href="https://www.festacatalunya.cat/fires/fires-mercats/mercat-setmanal-de-gelida"
   class="bg-white rounded-2xl event-card" data-event-id="18">
  <h3>Mercat setmanal de Gelida</h3>
  <span class="flex items-center bg-red-600"> 02/11/2026 - 02/11/2026 </span>
  <!-- Municipality -->
  <p class="text-gray-600 text-sm mb-1"> Gelida </p>
</a>
"""

MERCA_HTML = r"""
<script>self.__next_f.push([1,"[{\"clave\":\"mercadillo-de-abrera\",\"href\":\"/en.barcelona/mercadillo-de-abrera\",\"denominacion\":\"Mercadillo de Abrera\",\"lugar\":\"Abrera\",\"dias\":\"Martes\",\"horario\":\"de 8:00 a 14:00\",\"puestos\":100}]"])</script>
"""

GENCAT_ARTICLE = {
    "codi": "2026100700049",
    "urlFriendly": "xxi-cardoterror",
    "denominacio": "<p>21è Cardoterror</p>",
    "dataIniciFormatted": "28/10/2026",
    "dataFiFormatted": "01/11/2026",
    "dataInici": "Wed Oct 28 2026 00:00:00 GMT+0000",
    "dataFi": "Sun Nov 01 2026 00:00:00 GMT+0000",
    "gratuita": True,
    "tagsAmbits": ["agenda:ambits/cinema"],
    "llocs": {"municipi": "Cardedeu", "espai": "Teatre Auditori", "adreca": "Carrer X"},
    "espais": [],
    "descripcio": "<p>Festival de Cinema de Terror de Cardedeu.</p>",
}

GENCAT_PERMANENT = dict(GENCAT_ARTICLE)
GENCAT_PERMANENT["dataFiFormatted"] = "09/09/9999"
GENCAT_PERMANENT["dataFi"] = "Tue Sep 09 9999 00:00:00 GMT+0000"

CATALUNYA_COM = {
    "results": [
        {
            "category": "Agenda",
            "title": "Fira de la Tardor",
            "detailUrl": "/es/continguts/esdeveniments-agenda/fira-1-1-1",
            "location": "Cervera",
            "dateStart": "2026-11-01",
            "dateEnd": "2026-11-02",
            "type": "event",
            "imageAlt": "",
        },
        {
            "category": "Agenda",
            "title": "Evento de Madrid",
            "detailUrl": "/es/continguts/esdeveniments-agenda/madrid-1-1-2",
            "location": "Madrid",
            "dateStart": "2026-11-01",
            "dateEnd": "2026-11-02",
            "type": "event",
            "imageAlt": "",
        },
    ]
}


class TestFemturismeDates(unittest.TestCase):
    def test_single_day(self):
        self.assertEqual(
            parse_spanish_range("28 de octubre …", date(2026, 10, 28)),
            (date(2026, 10, 28), date(2026, 10, 28)),
        )

    def test_same_month_range(self):
        self.assertEqual(
            parse_spanish_range("Del 25 al 30 de octubre", date(2026, 10, 28)),
            (date(2026, 10, 25), date(2026, 10, 30)),
        )

    def test_cross_month_range(self):
        self.assertEqual(
            parse_spanish_range("Del 15 de octubre al 1 de noviembre", date(2026, 10, 28)),
            (date(2026, 10, 15), date(2026, 11, 1)),
        )

    def test_year_rollover(self):
        start, end = parse_spanish_range("Del 30 de diciembre al 2 de enero", date(2026, 12, 31))
        self.assertEqual(start, date(2026, 12, 30))
        self.assertEqual(end, date(2027, 1, 2))

    def test_garbage(self):
        self.assertEqual(parse_spanish_range("", date(2026, 1, 1)), (None, None))


class TestFestaCatalunyaParser(unittest.TestCase):
    def test_parse_cards(self):
        events = FestaCatalunyaSource()._parse_cards(FESTA_HTML)
        self.assertEqual(len(events), 2)
        first = events[0]
        self.assertEqual(first.title, "VITIS Aiguamúrcia")
        self.assertEqual(first.start, date(2026, 10, 30))
        self.assertEqual(first.end, date(2026, 11, 1))
        self.assertEqual(first.city, "Aiguamúrcia")
        self.assertEqual(first.category, "fiestas")
        self.assertTrue(first.url.startswith("https://www.festacatalunya.cat/festes/"))


class TestMercadillosParser(unittest.TestCase):
    def test_parse_entries(self):
        rows = _parse_entries(MERCA_HTML)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["clave"], "mercadillo-de-abrera")
        self.assertEqual(rows[0]["dias"], "Martes")
        self.assertEqual(rows[0]["horario"], "de 8:00 a 14:00")


class TestGencatMapping(unittest.TestCase):
    def test_event_mapping(self):
        ev = GencatSource()._to_event(GENCAT_ARTICLE)
        assert ev is not None
        self.assertEqual(ev.title, "21è Cardoterror")
        self.assertEqual(ev.start, date(2026, 10, 28))
        self.assertEqual(ev.end, date(2026, 11, 1))
        self.assertEqual(ev.city, "Cardedeu")
        self.assertEqual(ev.price, "Gratis")
        self.assertIn("/2026100700049/xxi-cardoterror", ev.url)

    def test_permanent_dates_are_sanitized(self):
        ev = GencatSource()._to_event(GENCAT_PERMANENT)
        assert ev is not None
        self.assertIsNone(ev.end)
        self.assertTrue(ev.extra.get("ongoing"))


class TestCatalunyaComMapping(unittest.TestCase):
    def test_scope_filter_happens_downstream(self):
        # el adaptador conserva ambos; el filtro de ámbito descarta el de Madrid
        from eventero.filters import apply_filters

        src = CatalunyaComSource()
        events = []
        for item in CATALUNYA_COM["results"]:
            from eventero.models import Event

            events.append(
                Event(
                    title=item["title"],
                    url=item["detailUrl"],
                    source=src.id,
                    source_name=src.name,
                    source_url=src.homepage,
                    start=date.fromisoformat(item["dateStart"]),
                    end=date.fromisoformat(item["dateEnd"]),
                    city=item["location"],
                    region=__import__("eventero.filters", fromlist=["region_for"]).region_for(
                        item["location"]
                    ),
                )
            )
        kept = apply_filters(events, date(2026, 11, 1), date(2026, 11, 7))
        self.assertEqual([e.title for e in kept], ["Fira de la Tardor"])


class TestModelHelpers(unittest.TestCase):
    def test_sanitize_sentinel_end(self):
        start, end, ongoing = sanitize_dates(date(2024, 2, 1), date(9999, 9, 9))
        self.assertEqual(start, date(2024, 2, 1))
        self.assertIsNone(end)
        self.assertTrue(ongoing)

    def test_dedupe_across_sources(self):
        from eventero.models import Event

        def ev(title, src, url, city="Cambrils"):
            return Event(
                title=title,
                url=url,
                source=src,
                source_name=src,
                source_url=url,
                start=date(2026, 11, 2),
                end=date(2026, 11, 15),
                city=city,
            )

        merged = merge_duplicates(
            [
                ev("Jornadas Gastronómicas del Langostino en La Ràpita", "a", "https://a/1", "La Ràpita"),
                ev("Jornades Gastronòmiques del Llagostí a La Ràpita", "b", "https://b/1", "La Ràpita"),
                ev("Fira del Bolet", "c", "https://c/1"),
            ]
        )
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0].extra.get("also_in"), [{"source": "b", "url": "https://b/1"}])


if __name__ == "__main__":
    unittest.main()
